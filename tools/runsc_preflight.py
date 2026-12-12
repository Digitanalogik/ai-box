"""Offline inspection of target runsc metadata. No runtime is installed here."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4

NEED = json.loads((Path(__file__).resolve().parents[1] /
                   "sensor/gvisor/required.json").read_text())


def inspect(text):
    """Recognize only the upstream documented textual format. Unknown -> closed."""
    points = {}
    sinks = set()
    for line in text.splitlines():
        p = re.fullmatch(r"Name: (\S+), optional fields: \[[^]]*\], context fields: \[([^]]*)\]",
                         line.strip())
        if p:
            name, fields = p.groups()
            if name in points:
                raise ValueError("ambiguous point")
            points[name] = set(fields.split("|"))
        elif line.strip() == "Name: " + NEED["sink"]:
            sinks.add(NEED["sink"])
    missing = {}
    for key in NEED["points"]:
        if key not in points:
            missing[key] = ["point_missing"]
        elif absent := sorted(set(NEED["context"]) - points[key]):
            missing[key] = absent
    if not sinks:
        missing["sink"] = [NEED["sink"]]
    return missing


ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "sensor/gvisor/pinned.json"


def load_manifest(path=PINNED):
    """The pin must be complete and reviewed. Empty values fail closed."""
    data = json.loads(Path(path).read_bytes())
    if type(data) is not dict:
        raise ValueError("manifest must be an object")
    if type(data.get("version")) is not str or not data["version"].strip():
        raise ValueError("pinned version missing")
    pin = data.get("runsc_sha256")
    if type(pin) is not str or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise ValueError("pinned runsc digest missing or invalid")
    return data


def run_preflight(exe, manifest, run, expected_sha=None):
    """Inspect a candidate runsc against the pin. Returns (record, failures).

    run maps a command list to its stdout bytes. failures is empty only when
    binary, digest, version and metadata all match. No record is returned
    until the digest is trusted.
    """
    if expected_sha is not None and expected_sha != manifest["runsc_sha256"]:
        return None, ("command line digest conflicts with the pin",)
    if exe is None:
        return None, ("runsc missing. No production gate was passed.",)
    binary = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if binary != manifest["runsc_sha256"]:
        return None, ("missing or mismatched trusted runsc digest",)
    version = run([exe, "--version"]).decode("utf-8").strip()
    stdout = run([exe, "trace", "metadata"])
    missing = inspect(stdout.decode("utf-8"))
    record = {"runsc_sha256": binary, "pinned_version": manifest["version"],
              "version_output": version, "runtime_verified": False,
              "metadata_sha256": hashlib.sha256(stdout).hexdigest(),
              "missing": missing}
    failures = []
    if version != manifest["version"]:
        failures.append("version does not match the pin")
    if missing:
        failures.append("point, field, sink or format mismatch")
    return record, tuple(failures)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha256",
                        help="trusted digest from release verification; must match the pin")
    parser.add_argument("--manifest", type=Path, default=PINNED)
    parser.add_argument("--record-dir", type=Path, default=ROOT / "out")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
    except (OSError, ValueError) as exc:
        sys.exit(f"BLOCKED: pinned manifest unusable: {exc}")

    def run(cmd):
        return subprocess.run(cmd, capture_output=True, check=True, timeout=10).stdout

    exe = shutil.which("runsc")
    try:
        record, failures = run_preflight(exe, manifest, run, args.expected_sha256 or None)
    except subprocess.CalledProcessError as exc:
        sys.exit(f"BLOCKED: runsc command failed with status {exc.returncode}")
    if record is not None:
        record["status"] = "verified" if not failures else "blocked"
        record["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        args.record_dir.mkdir(parents=True, exist_ok=True)
        target = args.record_dir / (f"preflight-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
                                    f"-{uuid4().hex[:8]}.json")
        target.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record if record is not None else {"blocked": list(failures)}, indent=2))
    if failures:
        sys.exit("BLOCKED: " + "; ".join(failures))


if __name__ == "__main__":
    main()
