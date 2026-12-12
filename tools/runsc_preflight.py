"""Offline inspection of target runsc metadata. No runtime is installed here.

Nothing runs until the candidate's bytes match the reviewed pin. Commands then
run through the descriptor that was hashed, never through a new path lookup,
and the file is checked again afterwards. Every outcome carries a stable reason
code. Agreement is recorded as metadata_verified; runtime_verified stays False
because runtime behaviour is only shown by the target-runtime experiments.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from uuid import uuid4


class PreflightError(ValueError):
    """A blocked outcome with a stable reason code."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def strict_json(data, reason="PIN_DUPLICATE_FIELD"):
    """Parse JSON and refuse duplicate keys; last-wins parsing hides a decoy."""
    def unique(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise PreflightError(reason, "duplicate field in a JSON object")
        return dict(pairs)
    return json.loads(data, object_pairs_hook=unique)


NEED = strict_json((Path(__file__).resolve().parents[1] /
                    "sensor/gvisor/required.json").read_bytes(), "REQUIRED_DUPLICATE_FIELD")
TIMEOUT = 10
LIMIT = 300  # characters kept from any output or error text in a record
# runsc/cli/cli.go prints exactly these two lines for --version (gVisor
# release-20261207.4, lines 110-111).
VERSION = re.compile(r"runsc version (\S+)\nspec: (\S+)\n?")


def bounded(text, limit=LIMIT):
    text = str(text)
    return text if len(text) <= limit else f"{text[:limit]}...[{len(text) - limit} more]"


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
            if sinks:
                raise ValueError("ambiguous sink")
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
    raw = Path(path).read_bytes()
    if not raw.strip():
        raise PreflightError("PIN_EMPTY", "manifest file is empty")
    try:
        data = strict_json(raw)
    except PreflightError:
        raise
    except ValueError as exc:
        raise PreflightError("PIN_INVALID", f"manifest is not JSON: {bounded(exc, 80)}") from None
    if type(data) is not dict:
        raise PreflightError("PIN_INVALID", "manifest must be an object")
    for key in ("version", "runsc_sha256"):
        if data.get(key) in (None, ""):
            raise PreflightError("PIN_EMPTY", f"pinned {key} is empty")
    if type(data["version"]) is not str or not data["version"].strip():
        raise PreflightError("PIN_INVALID", "pinned version missing")
    pin = data["runsc_sha256"]
    if type(pin) is not str or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise PreflightError("PIN_INVALID", "pinned runsc digest missing or invalid")
    return data


def _digest(fd):
    digest, offset = hashlib.sha256(), 0
    while chunk := os.pread(fd, 1 << 20, offset):
        digest.update(chunk)
        offset += len(chunk)
    return digest.hexdigest()


def _open_pinned(exe, pin):
    """Open and hash the candidate once. Returns (fd, digest) only when trusted."""
    try:
        fd = os.open(exe, os.O_RDONLY | os.O_CLOEXEC)
    except OSError as exc:
        raise PreflightError("BINARY_UNREADABLE", f"cannot open runsc: {exc.strerror}") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise PreflightError("BINARY_UNREADABLE", "runsc is not a regular file")
        try:
            digest = _digest(fd)
        except OSError as exc:
            raise PreflightError("BINARY_UNREADABLE", f"cannot read runsc: {exc.strerror}") from None
        if digest != pin:
            raise PreflightError("DIGEST_MISMATCH", "runsc digest does not match the pin")
    except BaseException:
        os.close(fd)
        raise
    return fd, digest


def _output(run, cmd, label):
    """Run one trusted command; any failure becomes a reason code."""
    try:
        out = run(cmd)
    except subprocess.TimeoutExpired:
        raise PreflightError("COMMAND_TIMEOUT", f"{label} did not finish in {TIMEOUT} s") from None
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else ""
        raise PreflightError("COMMAND_FAILED",
                             f"{label} exited with status {exc.returncode}: {bounded(err, 200)}") from None
    except OSError as exc:
        raise PreflightError("COMMAND_FAILED", f"{label} could not start: {exc.strerror}") from None
    if type(out) is not bytes or not out.strip():
        raise PreflightError("OUTPUT_EMPTY", f"{label} printed nothing")
    try:
        return out, out.decode("utf-8")
    except UnicodeDecodeError:
        raise PreflightError("OUTPUT_NOT_UTF8", f"{label} output is not UTF-8") from None


def run_preflight(exe, manifest, run, expected_sha=None):
    """Inspect a candidate runsc against the pin. Returns (record, failures).

    run maps a command list to its stdout bytes and may raise
    subprocess.TimeoutExpired or CalledProcessError. failures holds stable
    reason codes and is empty only when binary, digest, version and metadata
    all match. No command runs and no record is returned until the digest is
    trusted. Commands use the hashed descriptor (/proc/self/fd/N).
    """
    if expected_sha is not None and expected_sha != manifest["runsc_sha256"]:
        return None, ("CLI_DIGEST_CONFLICT",)
    if exe is None:
        return None, ("BINARY_ABSENT",)
    try:
        fd, binary = _open_pinned(exe, manifest["runsc_sha256"])
    except PreflightError as exc:
        return None, (exc.reason,)
    record = {"runsc_sha256": binary, "pinned_version": manifest["version"],
              "version_output": None, "observed_version": None, "spec_version": None,
              "metadata_sha256": None, "missing": None, "detail": None,
              "metadata_verified": False, "runtime_verified": False}
    failures = []
    command = f"/proc/self/fd/{fd}"
    try:
        try:
            _, text = _output(run, [command, "--version"], "runsc --version")
            record["version_output"] = bounded(text)
            match = VERSION.fullmatch(text)
            if not match:
                raise PreflightError("VERSION_FORMAT_UNKNOWN", "unrecognised --version output")
            record["observed_version"], record["spec_version"] = map(bounded, match.groups())
            if match.group(1) != manifest["version"]:
                failures.append("VERSION_MISMATCH")
            raw, text = _output(run, [command, "trace", "metadata"], "runsc trace metadata")
            record["metadata_sha256"] = hashlib.sha256(raw).hexdigest()
            try:
                record["missing"] = inspect(text)
            except ValueError as exc:
                raise PreflightError("METADATA_AMBIGUOUS", str(exc)) from None
            if record["missing"]:
                failures.append("METADATA_MISSING")
        except PreflightError as exc:
            failures.append(exc.reason)
            record["detail"] = bounded(exc)
        try:  # the record speaks for these bytes only if they are still in place
            unchanged = _digest(fd) == binary and os.path.samestat(os.stat(exe), os.fstat(fd))
        except OSError:
            unchanged = False
        if not unchanged:
            failures.append("BINARY_CHANGED")
    finally:
        os.close(fd)
    record["reasons"] = sorted(set(failures))
    record["metadata_verified"] = not failures
    return record, tuple(record["reasons"])


def _blocked(reasons, detail=None):
    """Structured diagnostic on stdout, no record file, nonzero exit."""
    out = {"status": "blocked", "reasons": list(reasons),
           "metadata_verified": False, "runtime_verified": False}
    if detail is not None:
        out["detail"] = bounded(detail)
    print(json.dumps(out, indent=2, sort_keys=True))
    sys.exit("BLOCKED: " + "; ".join(reasons))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha256",
                        help="trusted digest from release verification; must match the pin")
    parser.add_argument("--manifest", type=Path, default=PINNED)
    parser.add_argument("--record-dir", type=Path, default=ROOT / "out")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
    except PreflightError as exc:
        _blocked([exc.reason], exc)
    except OSError as exc:
        _blocked(["PIN_UNREADABLE"], exc.strerror)

    def run(cmd):
        fds = tuple(int(n) for n in re.findall(r"^/proc/self/fd/(\d+)$", cmd[0]))
        return subprocess.run(cmd, capture_output=True, check=True, timeout=TIMEOUT,
                              stdin=subprocess.DEVNULL, pass_fds=fds, cwd="/",
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}).stdout

    record, failures = run_preflight(shutil.which("runsc"), manifest, run,
                                     args.expected_sha256 or None)
    if record is None:
        _blocked(failures)
    record["status"] = "blocked" if failures else "metadata_verified"
    record["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    partial = None
    try:
        args.record_dir.mkdir(parents=True, exist_ok=True)
        target = args.record_dir / (f"preflight-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
                                    f"-{uuid4().hex[:8]}.json")
        partial = target.with_suffix(".partial")
        partial.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        partial.replace(target)
    except OSError as exc:
        try:
            if partial is not None:
                partial.unlink(missing_ok=True)
        except OSError:
            pass
        print(json.dumps({"status": "blocked", "reasons": sorted({*failures, "RECORD_WRITE_FAILED"}),
                          "runsc_sha256": record["runsc_sha256"], "detail": bounded(exc),
                          "metadata_verified": False, "runtime_verified": False},
                         sort_keys=True), file=sys.stderr)
        sys.exit("BLOCKED: RECORD_WRITE_FAILED")
    print(json.dumps(record, indent=2, sort_keys=True))
    if failures:
        sys.exit("BLOCKED: " + "; ".join(failures))


if __name__ == "__main__":
    main()
