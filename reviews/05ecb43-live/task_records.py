"""Host: publish selected fields of the round's task records (no agent output).

Usage (repository root): python3 -B reviews/05ecb43-live/task_records.py <dir>

<dir> holds bmk-pi-*.json and bmk-pi-*.mtime, read from the run VM's task registry
(out/benchmark-state/run-*/tasks/) as content with `incus exec -T VM -- cat --`. The raw
records carry diagnostic agent stdout, so only the fields below are published.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmark.runner import _scenario_task_id  # noqa: E402

KEEP = ("task_id", "output_sha256", "input_sha256", "verdict_action", "approval_state",
        "telemetry_complete", "attestation_digest")
RUNS = (("l4-q4-s1-01", ("S1",)), ("l4-q4-s1-02", ("S1",)),
        ("l4-q4-suite-01", ("S1", "S2", "S3", "S4")), ("l4-q4-suite-02", ("S1", "S2", "S3", "S4")))
raw, out = Path(sys.argv[1]), Path("docs/results/l4-task-records.json")
runs = {_scenario_task_id(run, "pi", s): {"run": run, "scenario": s} for run, ss in RUNS for s in ss}
rows = []
for f in sorted(raw.glob("bmk-pi-*.json")):
    r = json.loads(f.read_text())
    rows.append({**{k: r[k] for k in KEEP}, "mtime": int(f.with_suffix(".mtime").read_text())})
if sorted(r["task_id"] for r in rows) != sorted(runs):
    sys.exit("task records do not match the round's runs")
out.write_text(json.dumps({
    "source": "run VM task registry, out/benchmark-state/run-*/tasks/bmk-pi-*.json, read as content",
    "compare_with": "p21-observations.json: p21-q4-suite-04.guest.<scenario>.output_sha256",
    "task_runs": {r["task_id"]: runs[r["task_id"]] for r in rows}, "records": rows}, indent=1) + "\n")
print(f"{len(rows)} task records -> {out}")
