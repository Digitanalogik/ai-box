"""Read the open work in docs/ROADMAP.md."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WORK_ITEM = r"(?:[MP]\d+\.\d+|C\d+)"
COLUMNS = ["ID", "When", "Task", "Done when", "Size", "Refs"]


def open_work(page):
    """The table under "Open work" as {ID: [when, task, done when, size, refs]}.

    Every line with a "|" in that section has to be a complete row of this one table, and no other table of the
    page may list IDs. Anything else is an error, because readers of the page and of this list would see different rows.
    """
    if re.search(r"<!--|^\s*(```|~~~)", page, re.M):
        raise ValueError("ROADMAP.md: a comment or a code block hides rows from the reader")
    if page.count("\n## Open work\n") != 1 or len(re.findall(r"^[^\w\n]*ID[^\w\n]*\|", page, re.M)) != 1:
        raise ValueError('ROADMAP.md: expected one heading "Open work" and one table with IDs')
    section = page.partition("\n## Open work\n")[2].partition("\n## ")[0].splitlines()
    table = [number for number, line in enumerate(section) if "|" in line]
    if len(table) < 3 or table != list(range(table[0], table[-1] + 1)):
        raise ValueError('ROADMAP.md: expected a table with rows and without gaps under "Open work"')
    rows = []
    for line in section[table[0]:table[-1] + 1]:
        rows.append([cell.strip() for cell in line[1:-1].split("|")])
        if line[0] != "|" or line[-1] != "|" or len(rows[-1]) != len(COLUMNS):
            raise ValueError(f"ROADMAP.md: incomplete row: {line[:60]}")
    if rows[0] != COLUMNS or not all(re.fullmatch(":?-{3,}:?", cell) for cell in rows[1]):
        raise ValueError(f"ROADMAP.md: expected the columns {COLUMNS} and a line of dashes below them")
    items = {}
    for row in rows[2:]:
        if not all(row) or not re.fullmatch(WORK_ITEM, row[0]) or row[0] in items:
            raise ValueError(f"ROADMAP.md: empty cell, unknown ID or repeated ID: {row[:3]}")
        items[row[0]] = row[1:]
    return items
