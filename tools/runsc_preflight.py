"""Offline inspection of target runsc metadata. No runtime is installed here."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha256", help="trusted digest from release verification")
    args = parser.parse_args()
    exe = shutil.which("runsc")
    if not exe:
        sys.exit("BLOCKED: runsc missing. No production gate was passed.")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != args.expected_sha256:
        sys.exit("BLOCKED: missing or mismatched trusted runsc digest")
    result = subprocess.run([exe, "trace", "metadata"], capture_output=True, check=True,
                            timeout=10)
    missing = inspect(result.stdout.decode())
    print(json.dumps({"runsc_sha256": digest,
                      "metadata_sha256": hashlib.sha256(result.stdout).hexdigest(),
                      "missing": missing, "runtime_verified": False}, indent=2))
    if missing:
        sys.exit("BLOCKED: point, field, sink or format mismatch")


if __name__ == "__main__":
    main()
