# L4 live confirmation scripts, 2026-12-18

Helpers for the [L4 live confirmation](../../docs/results/l4-live-2026-12-18.md). Product revision `05ecb43`. The run VM `ib-l4-01` was an ephemeral copy of `agent-sandbox-step4-r2` with `eth0` masked as `none`. Nothing was pushed into the VM except the `git archive` tree, its host manifest and the witness. Neither script needs network access, and neither prints keys, prompts or model output.

| Script | Where | Purpose and observed result |
|---|---|---|
| [`task_records.py`](task_records.py) | host | Publishes [`l4-task-records.json`](../../docs/results/l4-task-records.json) from the 10 task records read as content from the run VM's registry (`out/benchmark-state/run-*/tasks/`). It keeps the digests, verdict, approval and telemetry fields and the file mtime. The raw records carry diagnostic agent stdout and stay out of the repository. |
| [`l4_check.py`](l4_check.py) | host | Recomputes every L4 claim from the committed ledgers and scorecards. For each of the 60 calls it checks the pinned values, the four new fields and `cache_state` on both sides against `prompt_cache_state` of the host's provider fields. It also checks settlement, which it recomputes from the ledger and counter deltas with the relay's `_usage_check()` (Astra AST-01), plus residency, sensor health, the records and the P2.1 output digests. It prints the warm call with its cold twin and the prompt-token sequences at the default and pinned temperature. Exits 0 on the committed evidence. A copy with three injected faults (a host temperature, a guest `cache_state` and a missing guest `top_k`) exited 1 and named all three, and so does a copy with a changed provider counter. |

The calibration in [`l4-observations.json`](../../docs/results/l4-observations.json) comes from the earlier round's [`calibrate.py`](../0fc7bc0-live/calibrate.py), unchanged.
