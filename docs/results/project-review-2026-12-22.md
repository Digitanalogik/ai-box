# Project review after v1.2.0: what to keep, what to remove, what is missing

Tatu asked for a review of the whole project: code, documents and way of working. It covers `175bf37` (`v1.2.0`) and was done by Claude Opus 5.6, which also wrote part of this code. No other model has checked it. What follows from it stands in the [roadmap](../ROADMAP.md).

## 1. In short

- **The core is sound.** One run is a readable sequence of nine steps, [mapped here](../CODE-MAP.md). The only package that the product needs is `jsonschema`. 720 tests take 8 seconds.
- **The weight is beside the core.** About 3,900 lines of code and tests are used by no run and no series, and another 3,100 belong to the frozen Stage 2. Together that is one line in six.
- **The five pages that every agent starts with were 104 KB long.** Most of it was history. Now they have 31 KB.
- **Claude Code never got our rules by itself,** and neither Claude Code nor Cline found the skills. Both are fixed.
- **The largest gaps are not in the code.** Nobody independent has attacked the gateway, the pass of a test is decided next to the agent's own code, and the tasks have become too easy to separate the clients.

## 2. What can go

No run and no series uses any of this. The last column says what has to change with it. `v1.2.0` keeps everything.

| What | Lines | Why nothing misses it | Change with it |
|---|---|---|---|
| First receiver: `observe/receiver.py`, `observe/queue.py` and ten test files | 1,092 + 1,744 | Only tests import it. Live runs use `sensor/gvisor/seccheck_receiver.py`. | `tests/test_observe_wal.py` imports it once |
| Phase-0 lab: `lab/{matrix,linux,gvisor}.py`, `lab/probe.c`, `sensor/linux.py`, `tests/test_gvisor.py` | 484 + 132 | Runs only through `make lab`, on the host's kernel | `tests/test_profile.py` uses `lab/gvisor.py`. Remove `make lab`, `make verify`, section 5 of `testing.md`, and `Session` in `observe/decision.py`. **Keep `lab/vm0/`:** live runs need it. |
| First drafts: `gateway/contract.py`, `controller/review.py`, `contracts/harness.md`, `tests/test_control.py` | 93 + 100 | Only this test imports them. The Finnish contract names limits that the gateway does not have. | The links to `harness.md` |
| The client `aimo` | 39 | Not in the relay, the build script or any series | Entries in `registry.py`, `launcher.py` and the wrapper tests |
| Functions that only tests call: `_copy_verified_artifact`, `result_to_record`, `validate_output_paths`, `build_runtime_env`, `all_specs`, `all_scenarios`, `classify_path`, and the unused `PROBLEM_KINDS` | 61 | No caller in the product | Their tests |
| Five unused imports | 5 | | |
| `run_m22`, `run_m23` and their helpers in `tools/m2_d1_spike.py` | 179 | The experiment is finished and [published](d1-gvisor-spike-2026-12-16.md) | With M3.26. `testing.md` and the Finnish guide still say how to repeat it. |
| **Frozen Stage 2,** if Tatu decides so: four gateway files, five test files, `k8s/` | 910 + 1,268 + 965 | Never run. Each change of the gateway has to keep it working. | Rules and documents that protect it |

## 3. What is hard to read

Of 974 functions outside the tests, 924 have at most 20 decision points. The other 50 are the hard ones to change. Nine have more than 40:

| Function | Lines | Decisions | The way out |
|---|---|---|---|
| `gateway/server.py::StreamSniffer._event` | 114 | 79 | One small reader for each API (M3.25) |
| `tools/bench_series.py::_judge` | 71 | 69 | A list of checks, each with its reason (with M3.21) |
| `tools/m2_d1_spike.py::run_pi` | 159 | 64 | A session object instead of eleven arguments (M3.26) |
| `images/verifier/verify.py::verify_workspace` | 274 | 56 | One helper for the verdict, which is spelled out six times (with P2.7) |
| `gateway/server.py::rebuild_anthropic`, `gateway/server.py::rebuild_responses` | 109, 94 | 46, 42 | One file for each API (M3.25) |
| `tools/bench_series.py::report` | 63 | 45 | Separate judging, averaging and printing (with M3.21) |
| `RunConfig.__post_init__`, `_validate_scalar_params` | 43, 49 | 44, 43 | Long but flat. Leave them. |

Three files hold too many jobs: `benchmark/runner.py` (2,536 lines), `orchestrator/docker_driver.py` (2,414) and `gateway/server.py` (2,380). The delivery journal in the driver is the clearest case. It belongs into `export/` (P2.3).

**One client, up to ten lists.** A new client has to be entered in up to five tables of `images/harnesses/registry.py`, in `launcher.py`, in the relay, in two sets of `bench_series.py` and in `build_images.sh`, plus the tests. One record for each client can feed them all (M3.23).

**One word, three meanings.** In the files of a series, `failed` stands for failed tests, for a task that ran out of time and for a result on hold. All 12 held Claude Code results are filed under it, although their tests passed (M3.30).

**The same thing several times.** Five modules have their own safe file walker. There are two Unix HTTP clients, two copies of `_validate_base_url`, and the largest budget and time are defined twice. Merge them when a slice touches them.

## 4. What agents get to see

| Tool | Rules before | Skills before | Now |
|---|---|---|---|
| Codex, Antigravity | `AGENTS.md` | Found in `.agents/skills/` | Unchanged |
| Claude Code | Only `CLAUDE.md`. Its request to read `AGENTS.md` [loads nothing](https://code.claude.com/docs/en/memory#agents-md). | [Not found](https://code.claude.com/docs/en/skills#where-skills-live) | `CLAUDE.md` imports `AGENTS.md`, `.claude/skills/` points to the skills |
| Cline | `AGENTS.md` and `.clinerules/` | [Not found](https://docs.cline.bot/customization/skills) | Reads `.claude/skills/` too |

This is from the documentation of the four tools. We have not started a new session of each one to see it.

The files in `.claude/skills/` are short pointers and not links to folders. `tools/bench_series.py` reads every tracked file, and a link to a folder would stop each series.

**One name has two meanings.** In this repository `/security-review` in Claude Code now runs our own rubric instead of the built-in review.

## 5. Statements that were wrong

All corrected on this branch, except the first, which is in a code file:

- The driver's description says that it prefers rootless Docker. It refuses it.
- The front page said that the code is unchanged since the LB1 tag. 20 files of code and configuration have changed.
- The roadmap said that no tag exists. `v1.1.0` and `v1.2.0` do.
- Codex was "in progress" and "review ready", although it is merged.
- `gateway/contract.py` was listed as a place where invariant I5 is enforced.
- Ten places promised that the tests take 5 seconds. They take 8.
- Stage 2 waited for ten live VM runs in a row. LB1, Codex and Claude Code ran in 33 fresh VMs without a repeated task. What is missing is a real cluster.

## 6. The way of working

**Keep:** another model reviews, evidence comes with checksums, a real client is recorded before anything is built, runs are broken on purpose, and Tatu's decisions stand on one page each.

**Add**, each as a rule that a machine or a checklist enforces:
- A reviewer says what was *not* covered. The report has a line for it.
- At most five things are under way, and startup reading stays below 40 KB. Tests check both.
- The changelog and the roadmap change with every merge, so that tags and documents agree.

**Stop:** status reports in the roadmap, numbers copied into several pages, a new family of IDs for each review, tests named after findings, type checks for our own internal calls, and raw evidence in the product repository.

## 7. How this was measured

- **Read:** all guides, decisions, rules and skills, and the main modules, some of them in part. Of the studies: Codex, the live round, Pi against Hermes and the gVisor experiment, and parts of both Claude Code studies and of the VM rehearsal.
- **Counted** with Python's `ast` module: a decision point is an `if`, loop, `except`, conditional expression, comprehension, `assert`, `case` or an extra `and`/`or`. Nested functions count on their own.
- **Callers** come from a search for imports and names in all tracked files. Before anything in section 2 is deleted, run the Docker tests and one rehearsal.
- **Run:** `make check` (720 tests, 11 skipped, 7.8 s).
- **Not run:** Docker tests, a VM, a model. No defect was searched for in the gateway: that is M3.8.
