# Project review after v1.2.0: what to keep, what to remove, what is missing

Tatu asked for a review of the whole project: code, documents and way of working. It covers `175bf37` (`v1.2.0`) and was done by Claude Opus 5.6, which also wrote part of this code. Two other models checked it at `xhigh` and approved it: GPT-6.3-Astra with nine findings ([section 8](#8-what-the-first-review-changed)), then Gemini 4 Neon with eight ([section 9](#9-what-the-second-review-changed)). What follows from it all stands in the [roadmap](../ROADMAP.md).

## 1. In short

- **The core is sound.** One run is a readable sequence of nine steps, [mapped here](../CODE-MAP.md). The only package that the product needs is `jsonschema`. 720 tests take 8 seconds.
- **The weight is beside the core.** About 4,500 lines, code and its tests, are used by no run and no series, and another 2,900 belong to the frozen Stage 2. Together that is one line of code in six. Some tests among them have to be moved first, because nothing else checks the live code behind them.
- **The five pages that every agent starts with were 104 KB long.** Most of it was history. Now they have 36 KB.
- **Claude Code never got our rules by itself,** and it did not find the skills. Both are fixed. The other three tools had both.
- **The largest gaps are in what is proven.** The newest part of the gateway has had no independent attack, the pass of a test is decided next to the agent's own code, and the tasks have become too easy to separate the clients.

## 2. What can go

No run and no series uses this code, and `v1.2.0` keeps all of it. Only the first part belongs to row P2.5.

### The scope of P2.5

One commit for each row, once Tatu has agreed to delete. We rehearsed the whole list in a copy of this branch. About 4,000 lines go, half of them tests. All remaining tests pass, and with the [three new tests](#new-tests-to-write-first) below no line that stays has lost its last test.

| What goes | Lines | Why no run misses it | Change with it |
|---|---|---|---|
| **First receiver:** `observe/receiver.py`, `observe/queue.py` and ten test files | 1,093 + 1,753 | Live runs use `sensor/gvisor/seccheck_receiver.py` | `test_resolved_run` in `tests/test_observe_wal.py`, a row in `CODE-MAP.md`, section 5 of `SECURITY.md` |
| **Phase-0 lab:** `lab/{matrix,linux,gvisor}.py`, `lab/probe.c`, `sensor/linux.py`, `LabScaffold` in `tests/test_gvisor.py`, and `check_binary` in `tools/runsc_preflight.py` | 488 + 24 | Runs only through `make lab`, on the host's kernel | `make lab`, `make verify`, section 5 of `testing.md` and of `SECURITY.md`, `test_non_regular_binary_does_not_launch` in `tests/test_profile.py`, and `test_saved_sample_matches_policy_and_schema` with its two fixtures, which only the lab can renew. Four other test modules still notice any change of the policy. **Keep `lab/vm0/wire.py` and `lab/vm0/canary.c`:** every live run needs them. |
| **First drafts:** `gateway/contract.py`, `controller/review.py`, `ReviewModel` and `Wire` in `tests/test_control.py` | 93 + 72 | Only these tests import them | A row in `CODE-MAP.md` |
| **The client `aimo`** | 39 | Not in the relay, the build script or any series | Its entries in `registry.py` and `launcher.py`. About 40 lines in three test files use the name as an example and need another client. |
| **Functions without a caller:** `result_to_record`, `validate_output_paths`, `_copy_verified_artifact`, `all_scenarios`, `classify_path`, the constant `PROBLEM_KINDS`, and in `registry.py` `build_runtime_env`, `_validate_api_key`, `_validate_model`, `all_specs`, `redact_text`, `redact_obj` and their two patterns. After the lab also `classify` and `plan` in `controller/policy.py`. | 102 | At most tests call them | `test_paths` in `tests/test_observe_wal.py`, three tests of `Policy` in `tests/test_audit.py`, and the last sentence on `registry.py` in `images/harnesses/README.md` |
| **`Session`** and `Result` in `observe/decision.py`, as the last step | 100 | Only the receiver, the lab and the drafts above use them. Live runs decide in `observe/collector.py`. | `test_clock_and_sequence` in `tests/test_observe_wal.py` |

Four unused imports can go too: `sys` in `images/sandbox-base/reference_harness.py`, `re` in `tests/test_gateway_adversarial.py`, `socket` and `attest` in `tests/test_p1_live_runner.py`. Each row also shortens the list of exceptions in `tests/test_traceability.py`, and `make check` says when. Leave `reviews/` alone: its scripts belong to their studies.

**These tests stay.** They use code from the table above, or stand in the same file. But they check code that live runs need.

| Tests | What they protect | What to do |
|---|---|---|
| `Pin` in `test_gvisor.py` (7), `Metadata` in `test_control.py` (2) | `tools/runsc_preflight.py`, which checks gVisor when a VM is set up | Keep them as they are |
| The 14 tests that use `result_to_record` | How the scorecard treats missing telemetry, a dead sensor and changed tests | Call `_convert_result` |
| `test_ast03_release_copy_detects_tamper_and_preserves_pending_state` | A result cannot be swapped between approval and delivery | Call `_stage_verified_copy` and `_publish_staged_file` |
| `test_malformed_base_urls_are_rejected_without_leaking_the_key` and `test_unknown_and_malformed_harness_ids_are_rejected` | `_validate_base_url`, which the runner uses, and `get` | Call `_validate_base_url` in the first, and drop the second call in the other. The other three tests of `build_runtime_env` and the one of `redact_text` go. |
| The 12 tests that use `all_specs` or `all_scenarios`, ten of them through `spec_of` or directly in `test_harness_wrappers.py` | Dockerfiles, client entries and task files | Loop over the IDs instead |
| `Decisions` in `test_audit.py` (21) | The decision rules, but through `Session` | Compare each rule with the tests of the collector, and move what is missing there. Counted in lines, only the second new test below is missing. |

<a id="new-tests-to-write-first"></a>

**Three new tests to write first.** Without them all tests still pass, but [`tools/covered.py`](../../tools/covered.py) names six lines of live code that no test reaches any more:

1. `controller/policy.py` refuses duplicate keys and invalid numbers.
2. `fact` in `observe/decision.py` reports a write to a place that it cannot classify.
3. `tools/runsc_preflight.py` refuses a gVisor binary that is missing, a link or a folder.

### Not in the scope of P2.5

- **The finished M2 experiments** go with M3.26: `run_m22`, `run_m23` and what only they use in `tools/m2_d1_spike.py` (225 lines), `lab/vm0/evidence.py` with the two templates beside it (244 lines), and five of the six tests in `tests/test_vm0_offline.py`. We rehearsed this too, and no line lost its last test. The result is [published](d1-gvisor-spike-2026-12-16.md). That study links to `evidence.py` and then has to link to the file at `v1.2.0`. `testing.md`, the Finnish guide and `lab/vm0/README.md` still describe the experiments.
- **`contracts/harness.md`** is a shared contract, so it needs a commit of its own that Tatu approves first. This Finnish draft names limits that the gateway does not have.
- **Frozen Stage 2** (four gateway files, five test files and `k8s/`: 910 + 1,268 + 965 lines) has never run, and each change of the gateway has to keep it working. It stays frozen until Tatu decides. Its unit tests are the only ones for five things that live runs rely on, and these need tests of their own first: a revoked key is refused at the reservation, a stop ends a reply in the middle of the stream, a refused request for the list of models, a broken line in a stream, and a broken JSON reply. A rehearsal showed exactly these five.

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

| Tool | Rules at `v1.2.0` | Skills at `v1.2.0` | Now | How we know |
|---|---|---|---|---|
| Claude Code 2.1.355 | Only `CLAUDE.md`. Its request to read `AGENTS.md` [loads nothing](https://code.claude.com/docs/en/memory#agents-md). | [Not found](https://code.claude.com/docs/en/skills#where-skills-live) | `CLAUDE.md` imports `AGENTS.md`, and `.claude/skills/` points to the skills | Seen before and after, with `claude -p "/context all"` |
| Codex 0.179.0 | `AGENTS.md` | Found in `.agents/skills/` | Unchanged | Seen before and after, with `codex debug prompt-input "hello"` |
| Antigravity | `AGENTS.md` | Found in `.agents/skills/` | Unchanged | Seen by Gemini in a new session on this branch |
| Cline 4.1.30 | `AGENTS.md` and `.clinerules/` | Found in `.agents/skills/` | Unchanged | Read in the code of the installed extension. Nobody has looked at a running session. |

Both commands list what a new session starts with and ask no model.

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
- A reviewer says what was *not* covered, and whether it was a check or an attack. The report has a line for both.
- Every new guard has failed once, on purpose, before it is handed in.
- A folder imports only from the folders below it. A test compares every import with one line in the [map of the code](../CODE-MAP.md#which-folder-may-import-which).
- At most five things are under way, and startup reading stays below 40 KB. Tests check both.
- The changelog and the roadmap change with every merge, so that tags and documents agree.

**Stop:** status reports in the roadmap, numbers copied into several pages, a new family of IDs for each review, tests named after findings, type checks for our own internal calls, and raw evidence in the product repository.

## 7. How this was measured

- **Read:** all guides, decisions, rules and skills, and the main modules, some of them in part. Of the studies: Codex, the live round, Pi against Hermes and the gVisor experiment, and parts of both Claude Code studies and of the VM rehearsal.
- **Counted** with Python's `ast` module: a decision point is an `if`, loop, `except`, conditional expression, comprehension, `assert`, `case` or an extra `and`/`or`. Nested functions count on their own.
- **Callers** come from a search for imports and names in all tracked files. Before anything in section 2 is deleted, run the Docker tests and one rehearsal.
- **Coverage:** for each of the 723 tests at `778f555` we recorded which lines it runs, to find code that only the tests in section 2 reach. Then we rehearsed the deletions in copies, one commit for each row, and compared before and after with `python3 -B -m tools.covered`. The tool runs both versions three times, because seven lines depend on timing. It shows lines, not meaning: a rule can lose its test although another test still runs the line.
- **Lines of code** are the lines of all Python, C, shell, YAML and Docker files outside `docs/`: 43,249 at `v1.2.0`.
- **Run:** `make check` at `v1.2.0` (720 tests, 11 skipped, 7.8 s). With the new tests of this branch there are 727.
- **Docker tests,** run on the host for the state after the second review: 8 of 8 passed in 17 s. The ninth runs only in the VM.
- **Not run:** a VM, a model. No defect was searched for in the gateway: that is M3.8.

## 8. What the first review changed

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

## 9. What the second review changed

Gemini 4 Neon checked the branch at `4afc85a`. It recorded for each test which lines it runs, compared every line of evidence in `SECURITY.md`, and tried 19 ways to get past the new tests. [The report in full](project-review-2026-12-22-gemini.md).

> **Verdict: APPROVE** (zero CRITICAL / HIGH findings; 7 MEDIUM + 1 NIT polish items worth fixing if you want this branch truly spotless before merge)

| # | Finding | What we saw | Correction |
|---|---|---|---|
| F-01 | On the roadmap page, a click on a link to a hidden row could lead nowhere | Not reproduced. Real mouse clicks in Firefox 162 worked, also twice on the same link. But after "back" or a new search, the opened row lost its marking. | The page builds its rows once and then only hides them, so neither can happen. Links to studies can be clicked now. |
| F-02 | The reader of the roadmap skipped some lines without a word | Confirmed | Every line of the table is a complete row or an error. There is one heading and one table, and nothing can hide in a comment or a code block. |
| F-03 | Rules and skills could be missing without a failing test | Confirmed | Empty folders, stray files, links, broken headers, and rules that stand only in a comment or a code block are errors |
| F-04 | A checksum file could be empty or lie in a subfolder | Confirmed | Every checksum file is read, none may be empty, and all evidence (565 JSON and 9 HTML files) has to be in one |
| F-05 | 19 names in the map of the code were not checked | Confirmed | All names are |
| F-06 | The list of code to delete was not complete | Confirmed, and there was more: `classify`, `plan`, `check_binary`, two more imports, and a larger M3.26 | Section 2 is written from a rehearsal |
| F-07 | The line about token use said more than its links showed | The statement holds: we counted all 945 runs again. The links did not lead there. | The line names the three series and links to them. The line above it says what was done to the sensor. |
| F-08 | Small things that stop a newcomer | Confirmed | The column title on the front page, names in the glossary, IDs for new rows, a line for documents and tools in the map, and one checklist for live studies |

**What we found in the same round:**

- Twelve of our own attempts got past the corrected tests at first. Among them were product code that imports from `tests/`, a roadmap table inside a comment, a pointer that said "do not", a linked folder one level higher, and evidence that is not JSON. In the end the tests noticed all 97 attempts and all 24 breaks of the round before.
- This page said that Cline did not find the skills. That came from its [documentation](https://docs.cline.bot/customization/skills), which names three folders. The installed version reads a fourth one, `.agents/skills/`.
- `images/harnesses/README.md` described a function as the check before each run, although no run calls it.
- The demo on the front page ends with no passed task and three alerts, as it should. The page did not say so, and it looked like a broken installation.
- Three tests of the outbound proxy failed by chance on a busy machine, once in 350 runs. The proxy was right: it had already answered and closed. The helper of these tests accepts that now.

**Its recommendations,** and where they are now:

| Recommendation | Now |
|---|---|
| Fix the direction of imports, with a test | [One line in the map of the code](../CODE-MAP.md#which-folder-may-import-which). Six old files are exceptions, and five of them go with P2.5 and M3.26. |
| Never copy security code of the host | A rule in [AGENTS.md §4](../../AGENTS.md#4-how-we-work) |
| Let complexity only go down | In the row M3.32 |
| Say whether a review is a check or an attack | In the [brief](../TEAM.md#1-brief), the review skill and the handoff |
| Name the break that made each new guard fail | In the handoff |
| A small tool for deletions | `tools/covered.py`. It names the same places that Gemini's and our own measurements had found. |
| Record which tools were seen loading the rules | Section 4 |
| Show the real flow instead of the generated picture | On the [front page](../../README.md#how-it-works) |

**The open decisions.** Gemini agrees with the recommendations in the [roadmap](../ROADMAP.md#waiting-for-tatu). For Stage 2 it proposes Astra's time and Claude's result: leave it frozen until right before M3.25, then move the five tests, tag it and delete it.

## 10. Not covered

Neither the reviews nor we have covered a live run, an attack on the gateway (M3.8), a running session of Cline, or the roadmap page in Chrome. No product code has changed on this branch.
