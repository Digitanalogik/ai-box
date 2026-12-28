"""The 48 columns of LB2's attempts.csv: who could still supply them when a client runs natively with a cloud model.
A reading of tools/bench_series.py and tools/bench_export.py. No native run has filled these columns yet."""

import csv

from common import AIBOX

GROUPS = {
    "same source as in the box": "run_id series round harness task memory_limit_mib started_unix solved missed_checks "
    "checks_total checks_passed lines_changed harness_s task_s",
    "reported by the client": "calls prompt completion cached reasoning uncached largest_prompt first_prompt window_pct "
    "calls_over_window largest_growth compactions tool_calls truncated model_s slowest_reply_s other_s ttft_ms",
    "from the kernel, in an ordinary container": "memory_mib cpu_s major_faults memory_stall_some_ms memory_stall_full_ms oom_kills threads_peak",
    "weaker: only the half about the task": "status reasons",
    "lost without the box": "clean rules programs short_limits",
    "lost with any cloud model": "gpu_wh gpu_mean_w tokens_per_s",
}
columns = next(csv.reader(open(AIBOX / "docs/results/lb2/attempts.csv")))
assert sorted(columns) == sorted(name for names in GROUPS.values() for name in names.split()), "a column is missing or counted twice"
print(len(columns), "columns")
for title, names in GROUPS.items():
    print(f"  {len(names.split()):2d}  {title}: {names}")
