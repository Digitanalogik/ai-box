"""Host: publish selected fields of the comparison's task records (no agent output).

Usage (repository root): python3 -B reviews/27d9844-live/task_records.py <dir>

<dir> holds bmk-*.json and bmk-*.mtime, read from the run VM's task registry
(out/benchmark-state/run-*/tasks/) as content with `incus exec -T VM -- cat --`. The raw
records carry diagnostic agent stdout, so only the fields below are published.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmark.runner import _scenario_task_id  # noqa: E402

KEEP = ("task_id", "output_sha256", "input_sha256", "verdict_action", "approval_state",
        "telemetry_complete", "attestation_digest", "exit_code")
ALL = ("S1", "S2", "S3", "S4")
RUNS = ([("hc-mock-01", "hermes", ("S1",)), ("hc-q4-hermes-s1-01", "hermes", ("S1",))]
        + [(f"hc-q4-{h}-suite-0{i}", h, ALL) for i in (1, 2, 3) for h in ("pi", "hermes")])
raw, out = Path(sys.argv[1]), Path("docs/results/hc-task-records.json")
runs = {_scenario_task_id(run, h, s): {"run": run, "harness": h, "scenario": s} for run, h, ss in RUNS for s in ss}
rows = []
for f in sorted(raw.glob("bmk-*.json")):
    r = json.loads(f.read_text())
    rows.append({**{k: r[k] for k in KEEP}, "mtime": int(f.with_suffix(".mtime").read_text())})
if sorted(r["task_id"] for r in rows) != sorted(runs):
    sys.exit("task records do not match the comparison's runs")
out.write_text(json.dumps({
    "source": "run VM task registry, out/benchmark-state/run-*/tasks/bmk-*.json, read as content",
    "compare_with": "p21-observations.json: p21-q4-suite-04.guest.<scenario>.output_sha256",
    "task_runs": {r["task_id"]: runs[r["task_id"]] for r in rows}, "records": rows}, indent=1) + "\n")
print(f"{len(rows)} task records -> {out}")
