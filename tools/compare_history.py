"""Re-run historical tests against today's code and expose all contract deltas.

Exit 0 only means the difference is exactly the documented version fixture
migration. Old suite return codes are reported independently. Requires Git.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

BASES = {
    "6a9cf71bb111a32a6f5de55c9f9b9efa623b3815": 106,
    "02afde7db9f56096463412a0f4b1ff4e844eacdd": 126,
    "113e4f62b50755c85efbcdd32061006eeb62f0bb": 147,
}
CHANGED = sorted("test_gvisor.Pin." + name for name in (
    "test_pass_records_full_result", "test_version_must_match_exactly",
    "test_metadata_gap_is_reported"))


def compare(commit, original):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args])
    git("merge-base", "--is-ancestor", commit, "HEAD")
    with tempfile.TemporaryDirectory() as d:
        for path in git("ls-tree", "-r", "--name-only", commit, "--", "tests").decode().splitlines():
            if not re.fullmatch(r"tests/[a-zA-Z0-9_]+\.py", path):
                raise ValueError("unrecognized historical test file")
            (Path(d)/Path(path).name).write_bytes(git("show", commit+":"+path))
        cmd = [sys.executable, "-B", "-m", "unittest", "discover", "-s", d]
        # A historical test launches its child with the fixture parent as cwd.
        # Resolve the current implementation explicitly in that child as well.
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=90,
                           env=dict(os.environ, PYTHONPATH=str(Path.cwd()),
                                    PYTHONDONTWRITEBYTECODE="1"))
        names = sorted(re.findall(r"^FAIL: \w+ \(([\w.]+)\)$", p.stderr, re.M))
        expected = (p.returncode == 1 and f"Ran {original} tests in " in p.stderr
                    and "FAILED (failures=3)" in p.stderr and names == CHANGED
                    and "VERSION_FORMAT_UNKNOWN" in p.stderr)
        if not expected:
            print(p.stderr, file=sys.stderr)
        return dict(commit=commit, basis=original, historical_exit=p.returncode,
                    failures=names, expected_difference=expected)


def main():
    report = [compare(c, n) for c, n in BASES.items()]
    print(json.dumps(report, indent=2))
    return int(not all(item["expected_difference"] for item in report))


if __name__ == "__main__":
    sys.exit(main())
