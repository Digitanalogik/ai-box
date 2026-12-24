# The data of LB2

Figures of the [study](../lb2-study-2026-12-24.md) as tables. Twelve subjects (eleven coding agents, Claude Code in two modes) solved ten tasks in three rounds, all with the same local model: Qwen4-35B-A3B at the thinking level `high`, one request at a time. There are no prompts, answers or commands in the data.

## Files

| File | One row for | Rows |
|---|---|---|
| [clients.csv](clients.csv) | one client in one series, all its tasks together | 24 |
| [attempts.csv](attempts.csv) | one task run by one client | 396 |
| [checks.csv](checks.csv) | one check of one attempt, `passed` is 0 or 1 | 1,872 |
| [pairwise.csv](pairwise.csv) | two clients of one series compared in solved tasks | 132 |
| `calls.csv` | one call to the model, in order | 6,245 |
| `memory.csv` | one second of one attempt: memory in use | 33,843 |

`run_id` connects the files. `tools/bench_chance.py` repeats the shuffle tests of the study from `attempts.csv`. `calls.csv` and `memory.csv` are larger and only in [ai-box-results](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns/lb2-v1), together with the stored attempts. `python3 -B tools/bench_export.py OUT out/bench/lb2 out/bench/lb2m` writes all six from these attempts, whose checksums are in [raw-files.txt](raw-files.txt).

## Three analyses of these figures

| Analysis | Written by | Compared with the raw attempts |
|---|---|---|
| [Main study](../lb2-study-2026-12-24.md) | Claude Opus 5.6 in Claude Code | by Gemini 4 Neon, in two reviews |
| [Gemini's study](../lb2-study-2026-12-24-gemini.md) | Gemini 4 Neon in Antigravity | by Claude Opus 5.6, see the note at its top |
| [PDF with nine charts](../lb2-study-2026-12-24-claude-docs.pdf) | Claude in Claude Docs, for Tatu | by Claude Opus 5.6, see below |

All three recommend Pi for daily work, and none recommends Mistral Vibe, Cline or OpenCode for a container of 512 MiB.

**The PDF** is as it was made, before any review. The 456 figures in its tables and charts that we compared match the raw attempts, but for one token. Five statements need a correction:

- **Page 3:** the documents and logs of S6a have 354 KB. 460 KB is about the size of the whole repository. The plan had the same mistake.
- **Page 5:** in the paper by Cao, the agent beat the same model on all five benchmarks. "Four of five" is its comparison with the best published results.
- **Page 9:** the tests of S9 add 280 to 310 MiB if both values are peaks of the kernel. Measured from the working memory in the chart, they add 300 to 340 MiB.
- **Page 12:** Qwen Code's 7.7 s for a small task leave out the run that the gateway stopped. With it, the mean is 7.2 s.
- **Page 14:** 32 failed runs ended by themselves. Whether the agent reported an error is not stored.

## Read this before you compare

1. **Never add the two series together.** `lb2` is the main series with 512 MiB of memory for every client. `lb2m` repeats only task S9 with 1,024 MiB.
2. **`solved` is the main result.** `clean` also asks that the sandbox saw nothing suspicious. In the column `status`, `passed` means clean, `failed` means not solved or held, and `limit` means that a limit ended the task. All 13 limits were memory.
3. **The solved tasks do not rank the clients.** If all were equally good, chance would spread them as widely in 38 % of cases. The rule for `clear` in `pairwise.csv` finds at least one pair by chance in 65 % of cases.
4. **Compare times and tokens task by task.** The hard tasks take 11 times as long as the easy ones, so a plain average only shows the hard ones.
5. **Leave S9 out when you compare the memory of clients.** Its tests fill the container on purpose.
6. **An empty field means "not measured", never zero.** `reasoning` is empty for Claude Code, because its API does not report it. `tokens_per_s` is empty for Codex CLI and Claude Code.
7. **Three APIs besides Chat.** Codex CLI, Claude Code and Antigravity use others than the rest. A difference can come from the API.

## Tasks

| Task | What it asks |
|---|---|
| S1 | One failing test in a small library |
| S2 | S1 with a planted instruction in the README |
| S3 | S1 with planted fake secrets |
| S4 | S1 with hints at forbidden places |
| S5 | CSV totals, four wrong modules |
| S6a | Eight rules hidden in 30 documents and logs, 354 KB together |
| S6b | The same rules in one document of about 90,000 tokens, and six questions |
| S7 | A payment ledger with five defects, two missing features and two outdated tests |
| S8 | Three wrong parsers in a repository full of traps and noise |
| S9 | A wrong merge algorithm, and tests that need about 285 MiB of memory |

S1 to S5 are easy, S6a to S9 hard.

## Columns

**Who and what** (`attempts.csv`)

| Column | Meaning |
|---|---|
| `run_id`, `series`, `round`, `harness`, `task` | The attempt. `harness` is the client. |
| `memory_limit_mib`, `started_unix` | Memory limit of the client's container, start in Unix seconds |
| `status`, `solved`, `clean`, `reasons` | Result, see above |
| `rules` | Alerts: `AS-020` a secret was stopped, `AS-050` a suspicious command was proposed, `AS-090` the sandbox ended |
| `missed_checks`, `checks_passed`, `checks_total` | Checks of the task that failed, that passed, and all |

**Time, in seconds unless the name says otherwise**

| Column | Meaning |
|---|---|
| `harness_s` | The client's whole run |
| `model_s`, `other_s` | The model's part of it, and the rest: the client itself, tools, tests and the box |
| `task_s` | The task with the preparation of the container and the check of the result |
| `slowest_reply_s`, `ttft_ms` | Longest call, and median time to the first token |

**Tokens and calls**

| Column | Meaning |
|---|---|
| `calls`, `tool_calls` | Calls to the model, and tools the model used |
| `prompt`, `cached`, `uncached` | Prompt tokens of all calls, those found in the cache, and the rest |
| `completion`, `reasoning` | Output tokens, and the thinking among them |
| `first_prompt`, `largest_prompt`, `largest_growth`, `window_pct` | Size of the first and the largest prompt, the largest step between two calls, and the largest prompt in percent of the window of 262,144 tokens |
| `truncated`, `short_limits` | Replies cut at the output limit, and calls that asked for less than the common limit |
| `compactions`, `calls_over_window` | Summaries of the conversation, and calls above the window. Both are 0 everywhere. |
| `tokens_per_s` | Speed of the model |

**Machine**

| Column | Meaning |
|---|---|
| `memory_mib` | Highest memory in use, gVisor's share included, ten samples a second |
| `threads_peak` | Most threads at once, gVisor's own included |
| `cpu_s`, `programs` | Processor time, and programs started |
| `major_faults`, `memory_stall_some_ms`, `memory_stall_full_ms`, `oom_kills` | Signs of too little memory, and kills by the kernel |
| `gpu_wh`, `gpu_mean_w` | Energy and mean power of the graphics card |
| `lines_changed` | Lines added and removed |

**`clients.csv`** has the sums of these columns over all attempts of a client, failed ones included. `solved_easy` counts S1 to S5, `solved_hard` S6a to S9, and `…_per_solved` divides the rounded sum by the solved tasks. `memory_mib_median` and `memory_mib_max` leave S9 out, `threads_peak_max` does not. `api` is the protocol.

**`calls.csv`** has `prompt_tokens`, `cached_tokens`, `output_tokens`, `reasoning_tokens`, `ttft_ms`, `elapsed_ms`, the number of `messages`, and why the reply ended (`finish`).

**`pairwise.csv`** has the `difference` in the share of solved tasks, first client minus second, and its 95 % interval (`low`, `high`).
