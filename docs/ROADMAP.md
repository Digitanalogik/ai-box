# Roadmap

Open work only. Finished work is in the [changelog](../CHANGELOG.md) and the [studies](results/README.md). Every row that was closed up to `v1.2.0`, with its evidence, is in the [roadmap of that version](https://github.com/Digitanalogik/ai-box/blob/v1.2.0/docs/ROADMAP.md).

**Where we are (2026-12-29, `v1.4.1`, series tag `benchmark-v3.0.0`).** Eleven coding agents run unmodified in the box, over four APIs (Chat Completions, Responses, Messages, and bridged Gemini for Antigravity `1.6.2`). LB1 and LB2 are published, LB2 with its [study](results/lb2-study-2026-12-24.md) and [all attempts](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb2-v1). LB3 (`benchmark-v3.0.0`, 660 tasks with Pi and seven local models) has now run: 591 of 660 solved, 580 clean, 20 h 09 min of task time, 5.649 kWh GPU energy, with three Finnish PDF summaries in [docs/fi/](fi/README.md); its English study and raw data publication are still open (M3.34). The sandbox, the gateway, the export gate and the scorecard work end to end in a VM without a network device. `runtime_verified` and `release_gate_opened` are still false.

**The two largest gaps**

1. **The secret scan of the gateway has known gaps** (M3.8). The [audit](results/audit-review-2026-12-27.md) split a secret over two fields in four ways, and the scan missed them all. A client has to do that on purpose. LB3 ran made-up tasks on local models, so Tatu decided to close the gaps after it.
2. **The benchmark compares costs, but hardly skill.** In [LB2](results/lb2-study-2026-12-24.md) the clients solved 24 to 30 of 30 tasks, and chance can explain that spread. Time, tokens and memory differ by factors of 2 to 5. LB3 ran the same ten tasks with seven local models and 22 combinations (M3.34): time and energy differed clearly, while none of the 28 planned comparisons established a skill difference. To compare the skill of clients we need about 40 hard tasks and a stricter rule for a clear difference (M3.37).

## Waiting for Tatu

Claude, Astra and Gemini recommend the same, except where names are given.

| Question | Recommendation |
|---|---|
| Which verdict counts for old series (M3.21)? | Today's rules in the whole report, with the stored verdict shown beside it. |
| Legacy code: move it to `lab/` or delete it (P2.5)? | Delete it in small commits, after its useful tests have moved. The tag `v1.2.0` keeps the rest. |
| Frozen Stage 2: keep it on `master`? | Not part of P2.5, and not urgent: nobody touches it before M3.8 is done. Claude and Gemini: right before M3.25, which rebuilds the gateway under it, give [five checks](results/project-review-2026-12-22.md#not-in-the-scope-of-p25) tests of their own, tag it `stage2-frozen` and delete it. Astra: keep it frozen for now, and decide on the removal separately. |

One old question can be closed: the 12 held Claude Code results cannot be approved or rejected any more. The series deleted each VM when its client was done, and the exported files went with it. New series keep them ([ADR-0014](adr/0014-keep-what-the-agent-wrote.md)).

<a id="56-tagged-harness-benchmark"></a>

## Open work

Size: **S** one sitting, **M** one slice, **L** several slices. The order inside each group is the priority. Fixes were held until LB3 finished (owner decision, 2026-12-28).

| ID | When | Task | Done when | Size | Refs |
|---|---|---|---|---|---|
| M3.34 | Now | LB3, `benchmark-v3.0.0`: publish the study, report and data for the completed 660-task run (Pi with seven local models, 22 combinations, S1 to S9 in three rounds) | Every task has a valid attempt or is listed as missing. The study says what each model and level solves and costs, how long their replies get, and whether the two files of Qwen4 differ. Study, report and data are published. | L | [Commands](testing.md#lb3) |
| C9 | Now | Close the model server to the local network | Port 8000 (Radiance) answers only the host and LibreChat's Docker bridge, checked from a second device on the LAN. Port 3080 is closed, or open on purpose. | S | SECURITY |
| M3.21 | Now | One verdict and one count of the tokens for each attempt in the series report | Status, reasons, figures and averages come from the same recomputed evidence, with a test. The report of `lb-dry4` no longer counts 40 passes that today's rules reject. It also checks the settings of a cut reply and marks the 28 planned pairs of LB3 ([audit](results/audit-review-2026-12-27-astra.md), A4 to A6). Done before the report of LB3. | S | Decision |
| P2.5 | Now | Remove code that no run uses | The [scope](results/project-review-2026-12-22.md#the-scope-of-p25) is gone, one commit for each row of it. The tests named there have moved, and [`tools/covered.py`](../tools/covered.py) finds no line that has lost its last test. | M | Decision |
| M3.8 | Now | Close the four gaps that the [audit](results/audit-review-2026-12-27.md) found in the secret scan of the gateway, and attack what it left out: interrupted streams on the Messages route | Each gap is a failing test first, then a fix. A model that did not write the code, or a person, has tried again to get a planted secret, a platform key and a call after a stop past it. Tatu signs off. | M | M3.34, SECURITY |
| M3.23 | Next | One record per client | Name, image, binary, arguments, API and tool names stand in one place. A test fails if another list appears. | S | M3.24 |
| M3.26 | Next | Give the host relay its own file and name | `tools/relay.py` holds only what live runs use. The finished M2 experiments are gone from `tools/` and `lab/vm0/`, as [rehearsed](results/project-review-2026-12-22.md#not-in-the-scope-of-p25). | M | P2.5 |
| M3.32 | Next | A linter and a complexity limit in CI | CI fails on an unused import or name, and on a function that is more complex than its recorded limit. Recorded limits only go down, and new functions stay at 20 decision points or below. | S | [Review](results/project-review-2026-12-22.md#3-what-is-hard-to-read) |
| P2.2 | Next | Pause the container at a timeout, and forward every fact of a gateway event | The timeout path pauses first, like the storage limit does. A refused call that also proposed a risky command raises both rules. | S | I4 |
| P2.3 | Next | Repair the delivery journal, and move it from the driver to `export/` | A release records its destination, a torn last line does not block the journal, and expiry is either used or removed. | M | I8, I9 |
| M3.25 | Next | One file per API in the gateway | `gateway/server.py` no longer asks which API it handles. The recorded requests of all clients are rebuilt byte for byte as before. | M | M3.8 |
| M3.24 | Next | One command that qualifies a client | Record, rehearse, run live and break on purpose are one tool under `tools/`, not scripts in `reviews/`. | M | M3.23 |
| C5 | Next | A golden VM without history | The template descends from a clean image, and no agent has ever run in its lineage. | S | [ADR-0002](adr/0002-adopt-nothing-new-lock-stack.md) |
| M3.30 | Next | One word for one result | In a series, `failed` means that the tests failed. A result on hold and a task that ran out of time get their own words. Maximum budget and time are defined in one place. | S | M3.21 |
| M3.27 | Next | Make a hold explainable | The result stores a digest of the command that raised `AS-050`, so a repeat can be compared. | S | [LB2](results/lb2-study-2026-12-24.md#what-the-box-saw) |
| M3.28 | Next | English live runbook | An operator can go from a clean host to the first live task with one English page. `testing.md` holds only the test tiers. | S | Docs |
| M3.37 | Later | A benchmark that can compare the skill of clients | Its plan answers every mistake that [LB2 found in itself](results/lb2-study-2026-12-24.md#what-we-got-wrong), with more hard tasks instead of more rounds. On the pilot, `tools/bench_chance.py` shows that equal clients would rarely look different. | L | M3.27, M3.30, [proposals](results/lb2-study-2026-12-24-claude-docs.pdf), [what we know](results/cloud-models-study-2026-12-28.md#7-harder-tasks-m337) |
| M3.29 | Later | Find a secret that is split into three or more pieces | The random splits of the [study](results/claude-code-study-2026-12-22.md#124-known-problems) are all found, without new false alarms. | M | M3.8 |
| P2.4 | Later | Scan what the model answers | A secret in a reply is blocked or reported, on all three routes. | M | I6 |
| C3 | Later | Keep the provider key away from other programs of the operator | The client that holds the key has its own user and no Incus rights. | M | I1 |
| C6 | Later | Sensor evidence for `AS-011`, `AS-012` and `AS-022` | Each rule fires in a live run on an action that the test caused. | L | I10 |
| C8 | Later | A deadline for each exchange with the guest | A guest that announces more bytes than it sends loses its session within a minute. Today only the limit of the whole session ends it, up to six hours. | S | I9 |
| M3.41 | Later | `make check` without a Docker socket | All tests pass, as the README promises. Today one stops. | S | [Study](results/cloud-models-study-2026-12-28.md#2-where-ai-box-stands) |
| M3.42 | Later | Take the unused cloud route out of the gateway | Its configuration names no cloud service, and no code or test needs one. A local model that fails still ends the call (I6). | S | [ADR-0016](adr/0016-local-only.md), with M3.25 |
| M4.3 | Parked | Stage 2 on Kubernetes, and the [ideas parked with it](https://github.com/Digitanalogik/ai-box/blob/v1.2.0/docs/ROADMAP.md#54-p3--parked--frozen-future-vision-0-effort-until-unlock-triggers-met) | Starts only with a real cluster or sponsor. The other condition, ten live VM runs in a row, is met: the three series ran in 33 fresh VMs without a repeated task. | L | Frozen |

**Outside our control.** `qwen38` refuses the prompts that Codex sends (HTTP 400 from its chat template). Try again after a Radiance update.

**Not planned.** For now, AI Box is for local use only ([ADR-0016](adr/0016-local-only.md)). What cloud models and the vendors' own clients would take is in a [study](results/cloud-models-study-2026-12-28.md).

## How we use this page

1. **At most five rows under Now.** To add one, finish or move one.
2. **One row, one result.** "Done when" names something that can be seen or run. Numbers and the story go into the study.
3. **Finished means gone.** Delete the row, add a line to the [changelog](../CHANGELOG.md), link the study, and put anything the next slice needs into the [lessons](LESSONS.md).
4. **A new idea is one line under Later.** It gets details when somebody starts it. Its ID is `M3.` and a number that was never used. The next free number is 43. Count it up here when you take it.
5. **One writer at a time** for the parts that every client shares: `images/harnesses/{registry,launcher}.py`, `benchmark/runner.py`, `gateway/server.py` and `tools/m2_d1_spike.py`.
6. **Attack first, then restructure.** M3.8 comes before M3.25, so that every attack becomes a test that protects the change.
7. **Tatu tags.** A measured series runs only from a published tag. A tag is never moved, and a fix needs a new tag and a new series.
