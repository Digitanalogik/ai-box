"""Read the work items of docs/ROADMAP.md."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WORK_ITEM = r"[MP]\d+\.\d+|C\d+"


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
