"""Read the open work in docs/ROADMAP.md."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WORK_ITEM = r"(?:[MP]\d+\.\d+|C\d+)"
COLUMNS = ["ID", "When", "Task", "Done when", "Size", "Refs"]


def open_work(page):
    """The table under "Open work" as {ID: [when, task, done when, size, refs]}.

    Every line with a "|" in that section has to be a complete row of this one table. Anything else is an
    error, because a row that is skipped here would still be visible on the page.
    """
    section = page.partition("\n## Open work\n")[2].partition("\n## ")[0].splitlines()
    table = [number for number, line in enumerate(section) if "|" in line]
    if len(table) < 2 or table != list(range(table[0], table[-1] + 1)):
        raise ValueError('ROADMAP.md: expected one table without gaps under "Open work"')
    header, _, *rows = [[cell.strip() for cell in section[number].split("|")[1:-1]] for number in table]
    if header != COLUMNS:
        raise ValueError(f"ROADMAP.md: expected the columns {COLUMNS}")
    items = {}
    for number, row in zip(table[2:], rows):
        if len(row) != len(COLUMNS) or not all(row) or not re.fullmatch(WORK_ITEM, row[0]) or row[0] in items:
            raise ValueError(f"ROADMAP.md: incomplete, repeated or unknown row: {section[number][:60]}")
        items[row[0]] = row[1:]
    return items
