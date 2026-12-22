"""Which lines have lost their last test since a commit? Run this before you hand in a deletion.

    python3 -B -m tools.covered master

It runs the tests of that commit and the tests of HEAD, and lists every line that both versions contain, that the
old tests always reached, and that no test reaches now. It ends with 1 if there is one, or if a test fails.

A line is known by its file, its function and its text. It may move inside its function, but a function that moves to
another file is not compared. Each version runs three times, because a few lines depend on timing. Code that a test
starts as a separate process is not seen, and a line that is reached may still be unchecked. Needs Python 3.12.
"""
import ast
from collections import Counter
from functools import reduce
import json
from operator import and_, or_
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNS = 3


def places(file, numbers=None):
    """Count (function, text) for these lines of a file, or for all of its lines."""
    source = file.read_text(encoding="utf-8")
    text, owner = source.splitlines(), {}

    def visit(node, name):
        for child in ast.iter_child_nodes(node):
            inner = name
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = f"{name}.{child.name}".lstrip(".")
                owner.update(dict.fromkeys(range(child.lineno, child.end_lineno + 1), inner))
            visit(child, inner)
    visit(ast.parse(source), "")
    return Counter((owner.get(n, "module"), text[n - 1].strip()) for n in numbers or range(1, len(text) + 1))


def record(result):
    """Run the tests in the current folder and write down which lines they reach, in any thread."""
    here, lines, monitoring = Path.cwd(), {}, sys.monitoring

    def on_line(code, number):
        if code.co_name != "__annotate__":  # since Python 3.14, type annotations run on demand
            lines.setdefault(code.co_filename, set()).add(number)
        return monitoring.DISABLE  # one visit is enough

    sys.path.insert(0, str(here))
    monitoring.use_tool_id(monitoring.COVERAGE_ID, "covered")
    monitoring.register_callback(monitoring.COVERAGE_ID, monitoring.events.LINE, on_line)
    monitoring.set_events(monitoring.COVERAGE_ID, monitoring.events.LINE)
    passed = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.discover("tests")).wasSuccessful()
    monitoring.set_events(monitoring.COVERAGE_ID, monitoring.events.NO_EVENTS)
    found = []
    for file, numbers in ((Path(name), numbers) for name, numbers in lines.items()):
        if file.is_file() and file.is_relative_to(here) and file.relative_to(here).parts[0] not in ("tests", "reviews"):
            found += [[str(file.relative_to(here)), *place, count] for place, count in places(file, numbers).items()]
    Path(result).write_text(json.dumps(found), encoding="utf-8")
    return 0 if passed else 1


def git(*command):
    return subprocess.run(["git", "-C", ROOT, *command], check=True, capture_output=True).stdout


def compare(base):
    if git("status", "--porcelain"):
        sys.exit("Commit first: this compares two commits.")
    with tempfile.TemporaryDirectory() as folder:
        folder, jobs = Path(folder).resolve(), {}
        for version, commit in (("old", base), ("new", "HEAD")):
            source = git("archive", commit)
            for run in range(RUNS):
                copy = folder / f"{version}{run}"
                copy.mkdir()
                subprocess.run(["tar", "-x", "-C", copy], input=source, check=True)
                with open(f"{copy}.log", "w", encoding="utf-8") as log:
                    jobs[copy] = subprocess.Popen([sys.executable, "-B", "-P", __file__, "--record", f"{copy}.json"],
                                                  cwd=copy, stdout=log, stderr=log)
        failed = [copy for copy, job in jobs.items() if job.wait()]
        if failed:
            print(Path(f"{failed[0]}.log").read_text(encoding="utf-8")[-3000:])
            sys.exit(f"A test fails in the {failed[0].name[:3]} version.")

        def lines(version, join):
            runs = [json.loads(file.read_text(encoding="utf-8")) for file in folder.glob(f"{version}?.json")]
            return reduce(join, (Counter({tuple(place): count for *place, count in run}) for run in runs))
        always, now, there = lines("old", and_), lines("new", or_), Counter()
        for name in {name for name, *_ in always}:
            if (folder / "new0" / name).is_file():
                there.update({(name, *place): count for place, count in places(folder / "new0" / name).items()})
    lost = sorted((always & there) - now)
    print(*(" · ".join(line) for line in lost), f"Lines that lost their last test: {len(lost)}", sep="\n")
    return 1 if lost else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--record":
        sys.exit(record(sys.argv[2]))
    sys.exit(compare(sys.argv[1]) if len(sys.argv) == 2 and not sys.argv[1].startswith("-") else __doc__)
