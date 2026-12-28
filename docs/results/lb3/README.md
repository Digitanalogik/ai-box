# The data of LB3

Figures of the [study](../lb3-study-2026-12-28.md) as tables. One coding agent, Pi `1.10.0`, worked on ten tasks in three rounds across seven local models and their thinking levels (22 combinations, 660 attempts), one request at a time, with a fresh model load before every task. There are no prompts, answers, commands or workspace files in the tables.

## Files

| File | One row for | Rows |
|---|---|---:|
| [clients.csv](clients.csv) | one model and thinking level, all 30 tasks together | 22 |
| [attempts.csv](attempts.csv) | one task run by one model and level | 660 |
| [checks.csv](checks.csv) | one check of one attempt, `passed` is 0 or 1 | 3,168 |
| [pairwise.csv](pairwise.csv) | two combinations compared in solved tasks | 232 |
| `calls.csv` | one call to the model, in order | 9,457 |
| `memory.csv` | one second of one attempt: memory in use | 72,465 |

`run_id` connects the files. `tools/bench_chance.py` repeats the shuffle tests of the study from `attempts.csv`. `calls.csv` and `memory.csv` are larger and only in [ai-box-results](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb3-v1), together with the 662 stored JSON files (`lb3-model-check.json`, `plan.json` and 660 attempts). `python3 -B tools/bench_export.py OUT out/bench/lb3` writes all six from these attempts, whose checksums are in [raw-files.txt](raw-files.txt).

The pre-run model check ([lb3-model-check-2026-12-28.json](../lb3-model-check-2026-12-28.json)) and service checksums ([lb3-service-2026-12-28.txt](../lb3-service-2026-12-28.txt)) stand next to the [recomputed report](../lb3-report.json) and the [pre-run service record](../lb3-model-service-2026-12-27.json); all are covered by [lb3-evidence.sha256](../lb3-evidence.sha256).

## Four analyses of these figures

| Analysis | Written by | Written for | Notes |
|---|---|---|---|
| [Main study](../lb3-study-2026-12-28.md) | Gemini 4 Neon | Full protocol evaluation (`M3.34`), in English | Answers all five research questions, tests H1–H8, classifies all 69 failures and audits 44 random solved workspaces |
| [LB3-AI-Factory.pdf](../../fi/LB3-AI-Factory.pdf) | ChatGPT 6.3 Astra | AI Factory decision memo, 7 pages in Finnish | Fixed-level cost/quality tables, S6b diagnosis, conditional retry post-hoc analysis and pilot proposal |
| [AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf](../../fi/AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) | Gemini 4 Carbon | Slide deck, 8 slides in Finnish | Pareto frontier, overthinking paradox, task anatomy and two-stage routing recommendation. One claim goes too far, see below. |
| [AI-BOX-LB3-Carbon-Audit.pdf](../../fi/AI-BOX-LB3-Carbon-Audit.pdf) | ChatGPT 6.3 Astra | Review of Carbon's deck and a continued synthesis, 9 pages in Finnish | Audits Carbon's claims against raw data (e.g. 20 h 09 min task time vs 21 h 38 min elapsed, 609 s non-model time on a clean S9 run, pairing sensitivity) |

All four agree on the counts, the tokens and the energy. Know three things before you quote them:

- **Two clocks.** The study gives agent time (`harness_s`). The three PDFs give task time (`task_s`), which adds the preparation of the container and the check of the result. For 30 tasks that is about 50 seconds more: 25.3 instead of 24.5 minutes for Muse Glimmer 1.5 `medium`.
- **"Guaranteed" is not measured.** Page 6 of Carbon's deck calls 30 of 30 with one retry guaranteed ("takuuvarma"). No retry was run. The deck combines rounds of the same data, and for Muse Glimmer 1.5 `medium` one failed task is replaced by another round. Page 8 of the audit corrects or narrows this and five other statements. The deck itself says on its last page that a new series has to test the retry.
- **Two ways to compare levels.** For H1 the study divides the tokens of all three rounds, the decision memo the medians of the rounds. Muse Glimmer 1.5 writes 2.6 or 2.8 times as much at its highest level. Five of six models pass the limit of 1.5 either way.

## Read this before you compare

1. **`solved` is the main result.** `clean` also asks that the sandbox saw nothing suspicious. In the column `status`, `passed` means clean (580 runs), `failed` means not solved or held (75 runs: 11 solved holds and 64 test failures), and `limit` means that a limit ended the task (5 runs, all 512 MiB memory).
2. **The solved tasks do not rank the models.** None of the 28 pre-registered pairs met the clear-difference criterion. If all 22 combinations were equally good, chance would spread them as widely in 20 % of cases and produce a 30/30 winner in 32 %.
3. **Time and energy differences are real.** Across 2,000 shuffles, chance never matched the observed spread in any of the six cost metrics.
4. **Compare times and tokens task by task.** The five hard tasks take more than 13 times as long as S1 to S5, so a plain sum reflects the hard tasks, while per-task ratios weight all ten tasks equally.
5. **Leave S9 out when you compare memory.** Its tests fill the container on purpose.
6. **Thinking level names are model-specific.** `low`, `medium`, `high`, `xhigh` and `max` follow each model's own interface and cannot be equated across models.
7. **Do not compare with LB1 or LB2.** Reply caps, task timeouts, per-model sampling, per-task cache resets and Radiance (`2.13.0`) all changed.

## Tasks

The ten tasks are unchanged from [LB2](../lb2/README.md#tasks): S1 to S5 (easy) and S6a to S9 (hard). Their manifest SHA-256 digests match LB2 byte for byte.

## Columns

All columns match [LB2](../lb2/README.md#columns), with two additions for multi-model series:

- `model` and `level` identify the local model and thinking level in `clients.csv`, `attempts.csv`, `calls.csv`, `checks.csv` and `memory.csv`.
- `pairwise.csv` includes `harness` (`pi`) and `compared`: `levels` compares every two of the 22 combinations of model and level (231 rows), and `models` every two models with the same levels, which are only the two files of Qwen4 (1 row). Only the 28 pairs named in [section 8 of the plan](../lb3-study-plan-2026-12-27.md#8-analysis) were pre-registered; the remaining rows are descriptive.
