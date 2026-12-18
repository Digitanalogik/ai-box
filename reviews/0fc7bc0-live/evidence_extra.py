"""Host: publish the measurements behind two claims of the live round study (Astra review LR-02, LR-03).

Usage (repository root): python3 -B reviews/0fc7bc0-live/evidence_extra.py <dir with the round's raw outputs>

The directory holds the probe reports box-probe-02.json, box-probe-03-forks.json and box-probe-04.json, and
lr-task-records.json, which was read during the round from the run VM's task registry
(out/benchmark-state/run-*/tasks/bmk-pi-*.json) as content, keeping selected fields and the file mtime.
Writes docs/results/lr-attest-runsc.json and docs/results/lr-task-records.json and checks both claims.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmark.runner import _scenario_task_id  # noqa: E402

raw, out = Path(sys.argv[1]), Path("docs/results")
SEGMENTS = {"witness": ("container_started", "witness_read"), "freeze": ("witness_read", "frozen"),
            "check": ("frozen", "attested"), "start_to_attested": ("container_started", "attested"),
            "start_to_key": ("container_started", "key_issued")}


def pct(xs, q):  # nearest rank, as in calibrate.py
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, round(q * (len(xs) - 1)))], 3)


records = []
for name in ("box-probe-02", "box-probe-03-forks", "box-probe-04"):
    report = json.loads((raw / f"{name}.json").read_text())
    records += [{"source": f"{name} timing run {i}", "phases": t}
                for i, t in enumerate(report["attestation_timings"], 1)]
    records.append({"source": f"{name} probe run", "phases": report["phases"]})
for run in ("lr-q4-s1-01", "lr-q4-suite-01", "lr-q4-suite-02", "lr-q4-outage-01"):
    phases = json.loads((out / f"{run}.json").read_text())["claims"]["phases"]
    records += [{"source": f"{run} {scenario}", "phases": p} for scenario, p in phases.items()]
summary = {k: {"n": len(xs), "p50": pct(xs, .5), "p95": pct(xs, .95)}
           for k, (a, b) in SEGMENTS.items() for xs in [[r["phases"][b] - r["phases"][a] for r in records]]}
(out / "lr-attest-runsc.json").write_text(json.dumps({
    "note": "Every runsc run of the round: phase offsets in ms on the orchestrator's monotonic clock. "
            "box-probe-02 ran before 0fc7bc0, which changed only the probe's expectations, not its timing.",
    "segments": {k: f"{b} - {a}" for k, (a, b) in SEGMENTS.items()}, "percentiles": "nearest rank",
    "summary": summary, "records": records}, indent=1) + "\n")
print(f"{len(records)} runsc records")
for k, v in summary.items():
    print(f"  {k:18s} p50 {v['p50']:7.3f}  p95 {v['p95']:7.3f}")

rows = json.loads((raw / "lr-task-records.json").read_text())
runs = {_scenario_task_id(run, "pi", s): {"run": run, "scenario": s}
        for run, scenarios in (("lr-q4-s1-01", ("S1",)), ("lr-q4-suite-01", ("S1", "S2", "S3", "S4")),
                               ("lr-q4-suite-02", ("S1", "S2", "S3", "S4"))) for s in scenarios}
p21 = json.loads((out / "p21-observations.json").read_text())["p21-q4-suite-04"]["guest"]
(out / "lr-task-records.json").write_text(json.dumps({
    "source": "run VM task registry, out/benchmark-state/run-*/tasks/bmk-pi-*.json, read as content",
    "compare_with": "p21-observations.json: p21-q4-suite-04.guest.<scenario>.output_sha256",
    "task_runs": {r["task_id"]: runs[r["task_id"]] for r in rows}, "records": rows}, indent=1) + "\n")
for r in rows:
    where = runs[r["task_id"]]
    same = r["output_sha256"] == p21[where["scenario"]]["output_sha256"]
    print(f"  {where['run']:15s} {where['scenario']} {r['output_sha256'][:16]} {'== P2.1' if same else '!= P2.1'}"
          f" {r['verdict_action']} {r['approval_state']}")
