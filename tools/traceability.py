"""Index the decision and task tables. Optional private source check, no import."""
import argparse
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PHASE0 = DOCS / "archive" / "phase0"
SOURCE_SHA256 = "241f500634dc4099f2edf77647c0c53ac6de2a6cdb322b422ce07405b1299141"


def rows(name, pattern, width, *, base=DOCS):
    records = {}
    for line in (base / name).read_text(encoding="utf-8").splitlines():
        if not line.startswith("| "):
            continue
        key, *data = [item.strip() for item in line.split("|")[1:-1]]
        if not re.fullmatch(pattern, key):
            continue
        if key in records or len(data) != width - 1 or not all(data):
            raise ValueError(f"{name}: ambiguous or incomplete {key}")
        records[key] = data
    return records


def index():
    return (rows("decisions.md", r"D\d+", 6, base=PHASE0),
            rows("backlog.md", r"\d+\.\d+", 6, base=PHASE0),
            rows("validation.md", r"[GBA]\d+", 4, base=PHASE0))


def check_private_export(path):
    """Match the cited rows directly without executing any embedded code."""
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("Wrong source version. No row correspondence claimed.")
    lines = source.decode("utf-8").splitlines()
    decisions, tasks, checks = index()
    for key, (refs, *_) in decisions.items():
        for ref in refs.split(", "):
            first = lines[int(ref)-1].split("|")[1]
            if not re.search(r"\b" + key + r"\b", first):
                raise ValueError(f"source mismatch {key} at {ref}")
    original = re.findall(r"^\| (\d+\.\d+) \|", "\n".join(lines[8143:8273]), re.M)
    carried = [t for t, row in tasks.items() if not row[1].startswith("★")]
    if len(original) != 48 or original != carried:
        raise ValueError("source backlog drift")
    tests = re.findall(r"^    def test_(\w+)\(", "\n".join(lines[2645:2830]), re.M)
    if tests != [c[0] for k, c in checks.items() if k.startswith("B")]:
        raise ValueError("B test order or names changed")
    g = sum(line.startswith("check(") for line in lines[7235:7354])
    if g != sum(k.startswith("G") for k in checks):
        raise ValueError("A gateway case count mismatch")
    scenarios = re.findall(r'"id": "(A\d+)"', "\n".join(lines[7416:7469]))
    if scenarios != [k for k in checks if k.startswith("A")]:
        raise ValueError("A scenario order mismatch")
    print(f"Verified source rows for {len(decisions)} decisions, {len(original)} tasks, "
          f"{len(tests)} B test names, {len(scenarios)} A IDs and {g} gateway checks by count.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Local copy of the exact source, not tracked")
    check_private_export(parser.parse_args().export)
