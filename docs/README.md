# Where to find what

For a change you need the first three pages and one line of the second table. Everything else is for looking things up.

## Start here

| Page | It answers |
|---|---|
| **Read first** | |
| [AGENTS.md](../AGENTS.md) | What are the rules? |
| [SECURITY.md](../SECURITY.md) | What do we protect against, what may run where, and what is proven? |
| [ROADMAP.md](ROADMAP.md) | What is open, and what comes first? Your row is enough. |
| **Look things up** | |
| [LESSONS.md](LESSONS.md) | What have we already learned the hard way? Read the part that matches your change. |
| [CODE-MAP.md](CODE-MAP.md) | Which function does what in one run, and which names mislead? |
| [GLOSSARY.md](GLOSSARY.md) | What does this word or ID mean? |

## What are you changing?

| Change | Read first | Code | Fast test |
|---|---|---|---|
| **Gateway**: requests, secrets, budget | [Gateway](architecture.md#33-hardened-llm-gateway-gateway) · [Barrier](architecture.md#2-causal-evidence-barrier--fail-closed-recovery) | `gateway/server.py`, `gateway/store.py` | `test_gateway_server`, `test_gateway_adversarial` |
| **Isolation**: container, limits, checks before the key | [Sandbox](architecture.md#32-sandbox-orchestrator--vm-boundary-orchestrator-egress-mockllm-toolsincus_labsh) | `orchestrator/docker_driver.py`, `orchestrator/attest.py` | `test_orchestrator_driver`, `test_orchestrator_attest` |
| **Sensor and alerts** | [What the trace can show](architecture.md#what-the-live-trace-can-establish) | `sensor/gvisor/`, `observe/collector.py`, `policy/sandbox.json` | `test_seccheck_receiver`, `test_observe_wal` |
| **Stopping a run** | [Enforcer](architecture.md#35-scoped-least-privilege-enforcer-enforcer) | `enforcer/enforcer.py` | `test_enforcer` |
| **Export and approval** | [Holds](architecture.md#typed-hold-recovery-paths-exportapprovalpy) · [Export](architecture.md#36-freeze-diffexport-gate-independent-verifier--scorecard-export-images-benchmark) | `export/` | `test_export_gate` |
| **Verifier and scorecard** | [Verifier](harness-benchmark.md#3-independent-test-verifier-imagesverifier) · [Scorecard](harness-benchmark.md#4-harness-trust--cost-scorecard-benchmarkscorecardpy-benchmarkrunnerpy) | `images/verifier/verify.py`, `benchmark/scorecard.py` | `test_benchmark`, `test_p1_live_runner` |
| **A client**: new or updated | [Wrappers](../images/harnesses/README.md) · [Checklist](results/claude-code-study-2026-12-22.md#10-lessons-for-the-next-client) | `images/harnesses/` | `test_harness_wrappers` |
| **Benchmark**: series and report | [Protocol](harness-benchmark.md#tagged-comparison) · [Live series](testing.md#live-series) | `tools/bench_series.py`, `tools/bench_export.py`, `tools/bench_chance.py`, `benchmark/runner.py`, `benchmark/hard/`. A new model: `gateway/models.py` | `test_bench_series`, `test_benchmark_runner`, `test_hard_tasks` |
| **Host side of a live run** | [Host inference](architecture.md#host-inference-for-an-offline-pi-run) | `tools/m2_d1_spike.py` | `test_p1_live_runner` |
| **The VM** | [VM lifecycle](testing.md#3-disposable-lab-vm-lifecycle-toolsincus_labsh) | `tools/incus_lab.sh` | None. Try it in a throwaway VM. |
| **Documents, rules, skills** | [Where a fact belongs](#where-a-fact-belongs) · [How we use the roadmap](ROADMAP.md#how-we-use-this-page) | `tools/traceability.py`, `tools/backlog.py` | `test_traceability` |
| **Our own tools**: worktrees, lost tests | [Worktrees](../AGENTS.md#2-worktrees) | `tools/wt.py`, `tools/covered.py` | `test_wt`, `test_covered` |

Run one test file with `python3 -B -m unittest tests.test_export_gate`, everything with `make check`. Changes to the gateway, isolation, sensor, export or verifier also need `make test-docker`. After a deletion, `python3 -B -m tools.covered master` names every remaining line that has lost its last test.

## The other pages

- [architecture.md](architecture.md): how the parts work together. [testing.md](testing.md): the three test tiers and every live procedure. [harness-benchmark.md](harness-benchmark.md): how clients are compared.
- [Studies](results/README.md): what we measured, by question. [Decisions](adr/README.md): what Tatu decided, one page each. [Scripts](../reviews/README.md) behind the studies.
- [TEAM.md](TEAM.md): who does what, from a slice to a merge. [CHANGELOG.md](../CHANGELOG.md): what each version added.
- [Finnish guides](fi/README.md), for people. They include the copy-paste live runbook, which has no English version yet (M3.28).
- [images/PROMPTS.md](images/PROMPTS.md): how the pictures were made.
- [k8s-deployment.md](k8s-deployment.md): Stage 2, frozen. Do not change it or the code it describes.
- [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev): everything from before `v1.0.0`, read-only. Commits and branches in studies from before 2026-12-20 refer to it.

## Where a fact belongs

Every fact has one home. Other pages link to it.

| Kind of fact | Home |
|---|---|
| Open work and its priority | [ROADMAP.md](ROADMAP.md) |
| A measured number, a test run, a commit as evidence | The [study](results/README.md) |
| A decision and its reason | An [ADR](adr/README.md), 40 lines at most |
| Something the next slice should know | [LESSONS.md](LESSONS.md), two sentences |
| How the system works today | [architecture.md](architecture.md) |
| How to run something | [testing.md](testing.md) |
| What a version added | [CHANGELOG.md](../CHANGELOG.md) |
| How a conclusion was reached, options that were dropped | Nowhere |

Studies and ADRs are never rewritten. Guides describe today: replace the old sentence instead of adding a dated one.
