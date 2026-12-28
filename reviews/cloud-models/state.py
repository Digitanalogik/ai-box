"""Numbers about AI Box as it is: the size of the repository, its open work, and what LB2's published table says about the tasks."""

import csv
import re
import subprocess
from collections import Counter, defaultdict

from common import AIBOX


def git(*args):
    return subprocess.run(["git", "-C", str(AIBOX), *args], capture_output=True, text=True, check=True).stdout.splitlines()


files = git("ls-files")
lines = {f: len((AIBOX / f).read_text().splitlines()) for f in files if f.endswith(".py")}
print(
    f"commit {git('rev-parse', '--short', 'HEAD')[0]}: {len(files)} files, {sum(lines.values()):,} lines of Python, "
    f"{sum(n for f, n in lines.items() if f.startswith('tests/')):,} of them tests"
)
print(
    "   largest modules:",
    ", ".join(f"{f} {n:,}" for f, n in sorted(((f, n) for f, n in lines.items() if not f.startswith("tests/")), key=lambda x: -x[1])[:4]),
)
print(
    "   decisions (ADR):",
    len([f for f in files if re.match(r"docs/adr/\d{4}-", f)]),
    "| the last:",
    max(f for f in files if re.match(r"docs/adr/\d{4}-", f)).split("/")[-1],
)

roadmap, when = (AIBOX / "docs/ROADMAP.md").read_text(), None
rows = defaultdict(list)
for line in roadmap.splitlines():
    if line.startswith("#"):
        when = line.strip("# ")
    elif found := re.match(r"\|\s*\**([MCP][\d.]+)\**\s*\|", line):
        rows[when].append(found[1])
print("   roadmap rows:", {k: v for k, v in rows.items()})

runs = [r for r in csv.DictReader(open(AIBOX / "docs/results/lb2/attempts.csv")) if r["series"] == "lb2"]
yes = lambda r, k: r[k] in ("1", "True", "true")  # noqa: E731
full = lambda r: r["checks_total"] not in ("", "0") and r["checks_total"] == r["checks_passed"]  # noqa: E731
print(
    f"LB2: {len(runs)} runs, {sum(map(full, runs))} passed all checks, {sum(yes(r, 'solved') for r in runs)} solved, "
    f"{sum(yes(r, 'clean') for r in runs)} clean"
)
by_task = defaultdict(list)
for r in runs:
    by_task[r["task"]].append(r)
print("   solved by task:", ", ".join(f"{t} {sum(yes(r, 'solved') for r in rs)}/{len(rs)}" for t, rs in sorted(by_task.items())))
hard = ("S6a", "S6b", "S7", "S8", "S9")
rounds = Counter((r["harness"], r["round"]) for r in runs if r["task"] in hard and yes(r, "solved"))
print(
    f"   the five hard tasks: {sum(yes(r, 'solved') for t in hard for r in by_task[t])} of {sum(len(by_task[t]) for t in hard)} "
    f"solved, all five in {sum(n == 5 for n in rounds.values())} of {len({(r['harness'], r['round']) for r in runs})} rounds"
)
per = Counter(r["harness"] for r in runs if yes(r, "solved"))
print("   solved by client:", ", ".join(f"{h} {n}" for h, n in per.most_common()))
print(f"   5 of 5 solved leaves room for a true rate from {0.025 ** (1 / 5):.0%} to 100% (exact 95% interval)")
