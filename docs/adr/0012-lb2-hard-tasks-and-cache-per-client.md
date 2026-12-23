# ADR-0012 — LB2: hard tasks, one thinking model, and a warm cache inside a client's turn

- **Date** 2026-12-23
- **Status** Accepted with the tag `benchmark-v2.0.0`. Points 1 to 4 requested by Tatu. Points marked † are Claude's additions. For LB2 it replaces the output limit of [ADR-0005](0005-common-chat-output-limit.md), the cache rule of [ADR-0006](0006-cold-cache-series.md) and the model list and limits of [ADR-0007](0007-models-and-reasoning-levels.md).

## Why

LB1 passed 720 of 720 tasks. It shows what a client costs, not which one is better. Since then the Codex, Claude Code and Antigravity adapters came with other process limits, and Radiance went from 2.5.0 to 2.11.0. No two of the published series can be compared.

## Decision

1. **One series for all 12 subjects** (11 clients, Claude Code in two modes), with S1–S5 and the hard tasks S6a, S6b, S7, S8 and S9.
2. **One model, one level:** `qwen4` at `high`, Tatu's candidate for daily work. Three levels would take days. Others can follow as series of their own.
   Sampling is what Qwen4 is published with: temperature 1.0, top_p 0.95, top_k 20, min_p 0, no penalties. Until now it was temperature 0.
3. **The model is loaded afresh when a client gets its new VM**, once per client and round, and not between tasks (`--cache-reset client`). A user keeps a warm cache too.
   The tool checks before every task that the model was not loaded by anyone else. If it was, it loads it again and records that.
4. **Every client gets a context of 262,144 tokens and 64,000 output tokens per reply**, thinking included. Until now it was 131,072 and 32,000, and at `high` honest thinking alone went past 32,000. A client that cannot turn its summary off starts it as late as it can, at 198,144 at most.
   Cline is the exception: the program always asks for 32,000. It takes part with that limit, and every result says so.
   To carry this, a reply may take 600 s (300 before), a request 4 MiB (1 before) and a reply 16 MiB (4 before). The larger sizes apply only to the relay of the benchmark.
5. **Hard tasks are judged by checks that the client never sees**†. They are part of the task's digest. The verifier only runs the client's code and reports the results, and the comparison happens outside it (P2.7). Changing anything under `tests/` still fails a task.
6. **Hard tasks get 30,000,000 tokens and 400 calls**†, because a full context window costs up to 260,000 tokens on every call. S1–S5 keep 2,000,000 and 100. The time limit stays at 3,600 s.
7. **S9 runs a second time with 1,024 MiB**†, as a series of its own ([ADR-0009](0009-configurable-memory-limit.md)). It shows whether memory or skill decided.
8. **A task without a valid attempt after three tries is skipped and listed as missing**†. Three such tasks in a row stop the series. A full context window counts as a limit of the client.
9. **The analysis is fixed before the run**† in the [study plan](../results/lb2-study-plan-2026-12-23.md).

## Consequences

- LB2 is not comparable with LB1, and token costs must be read with the cache: later tasks of a client find its fixed prompt there. The report counts cold starts and gives cached and uncached tokens.
- The clients speak four APIs. Pass rates, calls, time and memory are compared across all of them, with the API named. The rankings of the report stay separated by API.
- 12 × 10 × 3 = 360 tasks, and 36 more for S9 with 1,024 MiB.
