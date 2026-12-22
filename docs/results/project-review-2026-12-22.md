# Project review after v1.2.0: what to keep, what to remove, what is missing

Tatu asked for a review of the whole project: code, documents and way of working. It covers `175bf37` (`v1.2.0`) and was done by Claude Opus 5.6, which also wrote part of this code. GPT-6.3-Astra reviewed it at `xhigh` and approved it with nine findings. They are corrected here ([section 8](#8-what-the-review-changed)). What follows from it all stands in the [roadmap](../ROADMAP.md).

## 1. In short

- **The core is sound.** One run is a readable sequence of nine steps, [mapped here](../CODE-MAP.md). The only package that the product needs is `jsonschema`. 720 tests take 8 seconds.
- **The weight is beside the core.** About 3,900 lines, code and its tests, are used by no run and no series, and another 3,100 belong to the frozen Stage 2. Together that is one line in six. Some tests among them have to be moved first, because nothing else checks the live code behind them.
- **The five pages that every agent starts with were 104 KB long.** Most of it was history. Now they have 35 KB.
- **Claude Code never got our rules by itself,** and neither Claude Code nor Cline found the skills. Both are fixed.
- **The largest gaps are in what is proven.** The newest part of the gateway has had no independent attack, the pass of a test is decided next to the agent's own code, and the tasks have become too easy to separate the clients.

## 2. What can go

No run and no series uses this code, and `v1.2.0` keeps all of it. Only the first part belongs to row P2.5.

### The scope of P2.5

One commit for each row, once Tatu has agreed to delete.

| What goes | Lines | Why no run misses it | Change with it |
|---|---|---|---|
| **First receiver:** `observe/receiver.py`, `observe/queue.py` and ten test files | 1,093 + 1,753 | Live runs use `sensor/gvisor/seccheck_receiver.py` | `test_resolved_run` in `tests/test_observe_wal.py` |
| **Phase-0 lab:** `lab/{matrix,linux,gvisor}.py`, `lab/probe.c`, `sensor/linux.py` and `LabScaffold` in `tests/test_gvisor.py` | 484 + 24 | Runs only through `make lab`, on the host's kernel | `make lab`, `make verify`, section 5 of `testing.md`, and `test_saved_sample_matches_policy_and_schema` with its two fixtures, which only the lab can renew. Four other test modules still notice any change of the policy. **Keep `lab/vm0/`:** live runs need it. |
| **First drafts:** `gateway/contract.py`, `controller/review.py`, `ReviewModel` and `Wire` in `tests/test_control.py` | 93 + 72 | Only these tests import them | |
| **The client `aimo`** | 39 | Not in the relay, the build script or any series | Its entries in `registry.py` and `launcher.py`. Many tests use the name as an example and need another client. |
| **Functions without a caller:** `result_to_record`, `_copy_verified_artifact`, `build_runtime_env` with `_validate_api_key` and `_validate_model`, `all_specs`, `all_scenarios`, `classify_path`, `validate_output_paths`, the constant `PROBLEM_KINDS` and five imports | 79 | Only tests call them, and nothing at all calls the last three | `test_paths` in `tests/test_observe_wal.py` |
| **`Session`** in `observe/decision.py`, as the last step | 95 | Only the receiver and the lab above use it. Live runs decide in `observe/collector.py`. | `test_clock_and_sequence` in `tests/test_observe_wal.py` |

**These tests stay.** They use code from the table above, or stand in the same file. But they check code that live runs need, and no other unit test does.

| Tests | What they protect | What to do |
|---|---|---|
| `Pin` in `test_gvisor.py` (7), `Metadata` in `test_control.py` (2) | `tools/runsc_preflight.py`, which checks gVisor when a VM is set up | Keep them as they are |
| `test_requirements_fail_closed_with_untrusted_binary` and `test_launch_never_falls_back` in `test_gvisor.py`, `test_non_regular_binary_does_not_launch` in `test_profile.py` | The check of the gVisor binary in the same tool | Call the tool directly |
| The 14 tests that use `result_to_record` | How the scorecard treats missing telemetry, a dead sensor and changed tests | Call `_convert_result` |
| `test_ast03_release_copy_detects_tamper_and_preserves_pending_state` | A result cannot be swapped between approval and delivery | Call `_stage_verified_copy` and `_publish_staged_file` |
| The 5 tests that use `build_runtime_env` | `_validate_base_url`, which the runner uses | Call it directly |
| The 12 tests that use `all_specs` or `all_scenarios` | Dockerfiles, client entries and task files | Change the loop |
| `Decisions` in `test_audit.py` (21) | The decision rules, but through `Session` | Compare each rule with the tests of the collector, and move what is missing there |
| A new one | `controller/policy.py` refuses duplicate keys and invalid numbers. Today only tests of the first receiver and of `gateway/contract.py` reach this. | Write it first |

### Not in the scope of P2.5

- **The finished M2 experiments,** `run_m22`, `run_m23` and their helpers in `tools/m2_d1_spike.py` (179 lines), go with M3.26. The result is [published](d1-gvisor-spike-2026-12-16.md). `testing.md` and the Finnish guide still say how to repeat it.
- **`contracts/harness.md`** is a shared contract, so it needs a commit of its own that Tatu approves first. This Finnish draft names limits that the gateway does not have.
- **Frozen Stage 2** (four gateway files, five test files and `k8s/`: 910 + 1,268 + 965 lines) has never run, and each change of the gateway has to keep it working. It stays frozen until Tatu decides. Its unit tests are the only ones for five things that live runs rely on, and these need tests of their own first: a revoked key is refused at the reservation, a stop ends a reply in the middle of the stream, a refused request for the list of models, a broken line in a stream, and a broken JSON reply.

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

For Claude Code 2.1.355 we have seen it. `claude -p "/context all"` lists what a new session has loaded, without asking a model. With these changes it shows `AGENTS.md` and the three skills, at `v1.2.0` neither. For the other three tools the table rests on their documentation.

The files in `.claude/skills/` are short pointers and not links to folders. `tools/bench_series.py` reads every tracked file, and a link to a folder would stop each series.

**One name for one thing.** Claude Code has a built-in `/security-review`. A project skill with the same name would replace it, so our rubric is called `ai-box-review` in every tool.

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
- **Coverage:** for each of the 723 tests at `778f555` we recorded which lines it runs, to find code that only the tests in section 2 reach. This shows lines, not meaning: a rule can lose its test although another test still runs the line.
- **To compare before and after a deletion,** use `python3 -B -m trace --count --missing --coverdir DIR --module unittest discover -s tests`. It has three traps:
  - Leave out `--ignore-dir`. It goes by file name, and `gateway/server.py` would disappear without a word, because the library has a `server.py` too.
  - `test_batch_and_restart` fails. It has a limit of one second, and under `trace` it takes about five times as long.
  - The command ends with exit code 0 even when a test failed. Read its last lines.
- **Run:** `make check` at `v1.2.0` (720 tests, 11 skipped, 7.8 s). With the new tests of this branch there are 725.
- **Not run:** Docker tests, a VM, a model. No defect was searched for in the gateway: that is M3.8.

## 8. What the review changed

GPT-6.3-Astra checked the branch at `778f555`, recomputed the figures and found no error that blocks a merge.

| # | Finding | Correction |
|---|---|---|
| 1 | The list of code to delete contained useful tests | The whole list was measured. Section 2 now names every test that has to stay. |
| 2 | Row P2.5 had no clear end | It has a scope of its own, without Stage 2, the contracts and M3.26 |
| 3 | "Nobody independent has tried the gateway" was not true | Only its newest part is open, the earlier parts had reviews |
| 4 | `SECURITY.md` claimed more isolation than was seen | Each observation says what was tried. The channel from the VM to Incus is named. |
| 5 | The limit of five rows skipped a row that it could not read | Such a row is now an error |
| 6 | The test of the skills compared only their headers | It also checks the import in `CLAUDE.md` and where each pointer leads. A new session of Claude Code loads both. |
| 7 | Eight of the 17 checksum files have to be checked from the root | The page says so, and `make check` compares all 17 |
| 8 | A link to a row that the search had hidden led nowhere | The search is cleared first |
| 9 | `coder` was called the only model name an agent sees | It is the name that every client asks for. Replies carry the real one. |

A comparison of the old rules with the new ones, sentence by sentence, then brought back what the shorter text had lost. The most important one: third-party clients run only in **Incus KVM** copies.

**Not covered, by the review or by us:** the Docker tests, a live run, new sessions of Codex, Antigravity and Cline, and an attack on the gateway.
