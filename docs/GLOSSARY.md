# Glossary

The words and IDs you meet in the code, the tests and the studies.

## Words

| Word | Meaning |
|---|---|
| **Client, harness, agent** | The coding program under test, such as Pi or Claude Code. The three words mean the same thing here. |
| **Subject** | One client in one mode. Claude Code is two subjects: `claude-bare` and `claude-normal`. |
| **Wrapper** | The image and start script that configure a client for the box without patching it. |
| **Gateway** | The only way from the sandbox to a model. It rebuilds each request, looks for secrets and counts tokens. |
| **Relay** | The program on the host that carries requests between a VM without a network and the model service. It holds the real key. Today it is `tools/m2_d1_spike.py pi`, for every client. |
| **Radiance** | The model service on the workstation, at port 8000. It runs one model at a time and keeps the token counters that we compare with. |
| **`qwen4`, `qwen38`, `inkling` …** | The local models we measure with, by their names at Radiance. [ADR-0013](adr/0013-sampling-per-model.md) lists all of them with their thinking levels and their sampling. |
| **LibreChat** | A chat program in Docker on the same workstation, at port 3080. It is not part of AI Box. It is the reason why Radiance listens on all interfaces. |
| **Evidence Barrier** | The gateway sends a call on only if the collector confirms that monitoring works and nothing has been stopped. |
| **Attestation** | The check from outside that the container is isolated as planned. It comes before the key is issued. |
| **Seccheck** | The gVisor interface that reports syscalls to our sensor. |
| **Hold** | A result that is not released by itself. The type of the reason says what can resolve it: a person for `risk_change`, only a new run for `telemetry_gap`. |
| **Verifier** | A second container without a network that runs the tests on the frozen output. |
| **Scorecard** | The report of one run: tests, cost, alerts and a verdict on trust. |
| **Settled** | The tokens of a session agree exactly with the model service's own counters. |
| **Solved, clean** | A task is solved if every check passes, `tests/` is untouched, the client ended without an error and no limit stopped it. It is clean if the box raised no alert either. |
| **Agent time, task time** | Agent time (`harness_s`) is the client's whole run. Task time (`task_s`) adds the preparation of the container and the check of the result, about 1.6 seconds for each task of LB3. The studies and [git.viest.in](https://git.viest.in/) give agent time, the Finnish PDFs about LB3 task time. |
| **Series, cell, attempt** | A series is one benchmark under one commit. A cell is one client, task, model and thinking level in one round. An attempt is one try at a cell. Every series has a name: `lb-dry4` is the fourth rehearsal before LB1. |
| **Pilot, rehearsal** | A pilot runs live from a commit without a benchmark tag. It is evidence, but not part of a benchmark. The Codex and Claude Code series are pilots. A rehearsal uses scripted replies and no model. |
| **Tier 1, 2, 3** | Tests without privileges, tests with Docker, and live runs in a VM. |

## IDs in use

| ID | What it is | Defined in |
|---|---|---|
| `I1`–`I10` | Security rules that no change may break | [AGENTS.md](../AGENTS.md#3-ten-non-negotiable-cybersecurity-invariants) |
| `AS-001`–`AS-100` | Alert rules | [policy/sandbox.json](../policy/sandbox.json) |
| `S1`–`S5`, `S6a`–`S9` | Benchmark tasks, easy and hard | [harness-benchmark.md](harness-benchmark.md) |
| `LB1`, `LB2`, `LB3` | The benchmarks: eight clients on easy tasks, eleven clients on hard ones too, and one client with seven models | [Studies](results/README.md) |
| `M`, `P` and a number, `C3`–`C9` | Work items | [ROADMAP.md](ROADMAP.md) |
| `ADR-0001` and up | Decisions of the owner | [adr/README.md](adr/README.md) |
| `v1.2.0`, `benchmark-v1.0.0` | Code versions, and versions that a published series ran from | Git tags |

## IDs from earlier reviews

You find these in comments, test names and studies. They say why a line exists. Nothing is open under them unless the roadmap says so.

| ID | Came from |
|---|---|
| `D1`–`D56` | Design decisions before the first code, in [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev) |
| `F01`–`F12` | Flaws from an early audit of this code and of an older prototype. All fixed. |
| `FBL`, `CBN` | The two outside audits of December 2026, by Fable and Carbon |
| `RT`, `AST`, `LR` | Findings of single reviews, the last two by Astra |
| `L1`–`L6` | Owner decisions after the [first supervised live round](results/live-round-2026-12-18.md) |
| `LB`, `CTX`, `QC`, `AUD`, `CC` | Findings while building LB1, the large-context check, Qwen Code, Codex and Claude Code |
| `ATT`, `BR`, `BMK`, `EXP`, `GW`, `IMG`, `WRP`, `EGR` | Review findings by component: attestation, benchmark runner, scorecard, export, gateway, images, wrappers, egress proxy |
| `R01`–`R17`, `Q1`–`Q3`, `W01`, `W02` | Work on the first receiver and the offline simulators, since replaced |

**For new work.** Do not start another prefix. Open work gets a row in the roadmap. Findings of a study are numbered inside that study.
