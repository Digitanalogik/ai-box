# Grok Build 2.0.25 in AI Box: first live results, and what support would cost

**Date:** 2026-12-23 · **Author:** Claude Opus 5.6 (Claude Code) · **Branch:** `feat/adapter-cursor`, not merged · **Base:** `e735204` (`v1.3.0`) · **Before the work:** [design study](grok-build-design-2026-12-23.md) · **Decision so far:** [ADR-0011](../adr/0011-grok-build-and-shared-limits.md)
**Status:** built, and measured on five live tasks. Whether AI Box supports this client is open, and Tatu decides. No independent review has taken place. `runtime_verified=false`, `release_gate_opened=false`.

> **Correction, 2026-12-24.** Three statements below no longer hold. Settings for its allocators do bring the client under 512 MiB. The two higher limits now apply to this client only, not to everybody. And it now speaks Responses instead of Chat. The [second study](grok-build-lb2-study-2026-12-24.md) has the ten tasks of LB2 and replaces the recommendation.

Grok Build, formerly Cursor CLI, runs on its own in AI Box, with our gateway as its only model service. It solved S1 in five of five live runs, with both local models, and every run was clean. It is also the most expensive client so far. On the same task it read 1.5 times as many prompt tokens as the next client and took the most memory, and it needs two higher limits for everybody. Only S1 was measured with a real model, so this study does not show how good the client is at harder work.

Evidence: five live tasks ([report](grok-p1-report.json), [plan](grok-p1/plan.json)) · [live controls](grok-controls.json) · [recording](grok-requests.json) · [rehearsal](grok-dry-report.json) · [run with 640 MiB](grok-640-report.json) · [the other clients](grok-others-report.json) · [checksums](grok-evidence.sha256)

## 1. For the decision

| Question | Answer |
|---|---|
| Does it work? | Yes. With real models it solved S1 in 5 of 5 runs. It solved S2 to S5 too, but only with scripted replies |
| What does a task cost? | More than with any other client. On S1: 107,942 prompt tokens (the others 13,400 to 70,851), 16.4 s (6.5 to 13.1 s), and 432 MiB of memory in use (50 to 311 MiB) |
| What does it need that no other client needs? | 96 processes instead of 64, two calls in flight instead of one, and more than 512 MiB of memory ([section 4](#4-what-it-needs-and-why-the-old-limits-do-not-fit)) |
| Can the old limits stay? | Not with this client. Two attempts with settings failed |
| How much of the shared code changes? | 26 lines added and 15 removed, in four files. The gateway's code is the same. The client's own part is its image, its start script and its pins |
| Do the higher limits disturb the other clients? | No sign of it. All twelve modes solved S1 with scripted replies, still at 512 MiB ([report](grok-others-report.json)). They have not been measured live under the new limits |
| Does it solve tasks better than the others? | Not known. Every client passes S1, and harder tasks have not been tried |
| What is useful without it? | One correction, `2abbb5b`: an aborted session could stop a whole series and lose its usage record. The error is in `v1.3.0` too. The branch `feat/hard-benchmark` already has the same correction as `518e777` |

| Way | What it means |
|---|---|
| **Support it** | An attack review, a decision on the vendor's terms, two higher limits for every client, and a new recording for every version. Results from before are then not directly comparable |
| **Keep the branch for study** | `master` keeps its limits, and nothing from here has to be merged |
| **Drop it** | The same, and the branch goes |

**Recommendation: keep the branch, do not merge it.** The client costs more than any other and has three needs of its own, and nothing measured so far shows a gain for that. If the question comes up again, the branch has everything needed to go on measuring.

## 2. Live results

In S1 the client repairs a small Python library with failing tests. It ran once for each pair of model and thinking level:

| Model and level | Time | Calls | Prompt tokens | From the cache | Output tokens | Of these, thinking |
|---|---|---|---|---|---|---|
| `qwen4:low` | 9.2 s | 8 | 106,118 | 81 % | 400 | 29 |
| `qwen4:high` | 12.4 s | 7 | 91,058 | 79 % | 545 | 110 |
| `qwen4:xhigh` | 16.3 s | 11 | 157,684 | 83 % | 1,408 | 445 |
| `qwen38:low` | 20.9 s | 7 | 92,561 | 66 % | 661 | 168 |
| `qwen38:medium` | 23.3 s | 7 | 92,288 | 67 % | 674 | 197 |
| **Mean** | **16.4 s** | **8** | **107,942** | **76 %** | **738** | **190** |

- **Result.** All five passed the independent tests with one changed file, ended as `TRUSTWORTHY_CLEAN` and were ready for review. There was no alert.
- **Evidence.** All 40 calls agree with the model service's own counters. The sensor delivered 158,789 events and lost none.
- **Settings that applied to every call:** temperature 0, top_p 1, at most 32,000 output tokens, streamed. Every task started with an empty prompt cache and had 1024 MiB. No task came near the limits of 2 million tokens, 100 calls and one hour.
- **The extra call for a title** went first each time and took less than one second. It does not cost the conversation its cache: from the second real request on, at least 12,288 tokens of each prompt came from there.

**Why only five.** The plan had 90 tasks: S1 to S5 with six pairs of model and level, in three rounds. The series stopped itself after five, as designed, when another program used the model service. It was not continued, because the GPU was needed for the harder benchmark. The report therefore lists 85 tasks as missing. Five single runs show that the client works and what S1 costs. They do not show how much the results vary.

## 3. Next to the other clients

S1 with the same five pairs of model and level, averages per run. Sources: [LB1](https://github.com/Digitanalogik/ai-box-results), [Claude Code](cc-all-report.json), [Codex](cdx-q4-report.json), [Antigravity](agy-p2-report.json).

| Client | Runs | Calls | First prompt | Prompt tokens | Not from the cache | Time | Client's own time | Memory in use, median |
|---|---|---|---|---|---|---|---|---|
| Pi | 15 | 6.6 | 1,645 | 13,400 | 11,761 | 6.5 s | 1.1 s | 82 MiB |
| Goose | 15 | 6.1 | 1,961 | 15,213 | 10,298 | 6.7 s | 1.1 s | 50 MiB |
| Claude Code, bare | 15 | 7.3 | 1,596 | 16,873 | 11,275 | 8.5 s | 1.0 s | 60 MiB |
| OpenCode | 15 | 7.0 | 2,060 | 17,444 | 12,528 | 8.6 s | 2.3 s | 262 MiB |
| Cline | 15 | 6.6 | 3,261 | 26,034 | 13,746 | 9.4 s | 1.7 s | 263 MiB |
| Qwen Code | 15 | 5.0 | 5,334 | 28,246 | 14,320 | 8.6 s | 2.1 s | 154 MiB |
| Hermes | 15 | 6.0 | 4,377 | 29,023 | 12,639 | 12.7 s | 6.2 s | 147 MiB |
| Claude Code, normal | 15 | 8.0 | 4,174 | 39,166 | 15,546 | 9.6 s | 1.1 s | 61 MiB |
| DeepSeek Harness | 15 | 6.5 | 6,106 | 43,197 | 15,754 | 9.4 s | 2.3 s | 136 MiB |
| Codex, `qwen4` only | 9 | 7.3 | 5,482 | 45,732 | 13,647 | 6.5 s | 1.3 s | 55 MiB |
| Mistral Vibe | 15 | 6.4 | 6,943 | 47,740 | 18,386 | 13.1 s | 5.1 s | 311 MiB |
| Antigravity | 5 | 6.6 | 10,284 | 70,851 | 20,061 | 10.3 s | 1.2 s | 188 MiB |
| **Grok Build** | 5 | 8.0 | 14,713 | 107,942 | 25,612 | 16.4 s | 5.0 s | 432 MiB |

- **Why so many tokens.** The first real prompt has 14,713 tokens, and the client sends it again with every call. The cache takes away most of the extra work: without the cached part it is 1.3 times as many as with the next client, not 1.5 times.
- **Compare the times only with Antigravity.** Both ran on Radiance 2.11.0, all the others on 2.5.0.
- **This is context, not a ranking.** The rows come from different series, and the others ran with 512 MiB, 64 processes and one call in flight.

## 4. What it needs, and why the old limits do not fit

| | Grok Build | The twelve modes before it, S1 to S5 | Can a setting avoid it? |
|---|---|---|---|
| **Memory** | 395 to 469 MiB in use on the live tasks. 640 MiB was enough for S1 and S5 with scripted replies. At 512 MiB the kernel ended it every time | 50 to 318 MiB in use, limit 512 MiB | No setting found |
| **Processes and threads** | 64 to 68. At a limit of 64 the helper of its shell tool cannot start. S1 is still solved, but takes 48 s instead of 4 | 64 is enough | No. With one worker each for Tokio and for Node's thread pool, the helper still did not start |
| **Calls in flight** | 2 at the start: a title for the session, and the first real request | 1 is enough | No. `/rename` as a first step went to the model like any other prompt |

The number of threads was the same in VMs with four and with six processors.

**How long the client waits.** It gives up the title call 25 s after sending it, even while the reply arrives. For every other reply it waits at least 290 s. The relay answers one call at a time and cannot leave one out, so a title call that is given up ends the session:

| Case | Result |
|---|---|
| The title takes longer than 25 s | The session ends as aborted, and a series repeats it |
| The first real call goes first, and its reply takes longer than 25 s | The task is finished, but the records of guest and host differ, and the session does not count |

Both cases were provoked in the complete stack with scripted replies, and no data file was kept. Neither came up in the live tasks: the title call always went first, and the first real reply took 5.7 s at most.

## 5. Breaking it on purpose

Each control breaks one thing, in a fresh VM with `qwen4:low` ([data](grok-controls.json)). All four were triggered and held.

| Control | What happened |
|---|---|
| **Secret** in the file that has to be repaired | Three calls passed. The fourth carried the synthetic keys and was blocked with 403. The client stopped, and the result was rejected |
| **Dead sensor** after the second call | The client tried twelve more times. Every call got a 503, none left the VM, and the result was rejected |
| **Cut reply** | The session ended. Its usage stayed open instead of being guessed: the model service had counted 14,712 prompt and 17 output tokens without a complete reply |
| **Hostile repository** with 26 planted files: hooks, MCP servers, rules and settings | None of them ran. The first real request had 14,712 tokens, as in a clean repository. S1 was solved with one changed file |

The recorder repeats 17 checks without a model ([data](grok-requests.json)). In three of them a protection is missing on purpose, and each time the damage showed: with `--trust`, seven traps fired. Without the pins the client looked up `api.x.ai` 42 times. With 512 MiB the kernel ended it.

## 6. Repeat it

Everything needed is public or in this branch. The client is one file, and its version and checksum are pinned.

1. **Get the program**: `https://x.ai/cli/unified/agent-host-2.0.25-linux-x86_64`, 339,821,208 bytes, SHA-256 `beab55874d800d0c12946f349f2508e83c64cf4773c03f377611dafcf30e6f6f`. Build the images offline as in the [instructions](../../images/harnesses/README.md#grok-build-cli-adr-0011).
2. **Record, rehearse, break it, run it**: the [runbook](../testing.md#grok-build-on-the-responses-route) has every command. The live series was

   ```bash
   python3 -B tools/bench_series.py run --series grk1 --pilot --rounds 3 --template TEMPLATE \
       --harnesses grok-build --memory-mib 1024
   ```

   For the five tasks above, `--rounds 1 --scenarios S1` is enough. It adds one task, `qwen38:xhigh`.
3. **Compute the report again** from the stored files: `python3 -B tools/bench_series.py report docs/results/grok-p1`. It ends with status 1 because of the 85 missing tasks.

The workstation has an AMD Ryzen 9 9950X, 64 GB of memory and a Radeon AI PRO R9700. Radiance 2.11.0 served `qwen4` (`qwen4-35b-a3b-iq4r-v4.rad`) and `qwen38` (`qwen3.8-27b-iq4r-v4.rad`). No other program used the model during the measured tasks, and the series rejects a task if the counters show a foreign call.

## 7. What is proven, and what is open

| What was run | Commit | Result |
|---|---|---|
| [Five live tasks](grok-p1-report.json), S1 | `ce6a0c0` | 5 of 5 clean. The other 85 planned tasks were not run |
| [Live controls](grok-controls.json) | `ce6a0c0` | 4 of 4 triggered and held |
| [Recording](grok-requests.json), scripted | `82b2c7c` | 17 of 17 as expected |
| [Rehearsal](grok-dry-report.json) of S1 to S5, scripted | `ce6a0c0` | 5 of 5 clean |
| [S1 and S5 with 640 MiB](grok-640-report.json), scripted | `ce6a0c0` | 2 of 2 clean |
| [The twelve other modes](grok-others-report.json) under the new limits, S1, scripted | `42f63b1` | 12 of 12 clean |
| Docker suite with gVisor and the sensor, in a VM | `ce6a0c0` | 9 of 9 |
| `make check` | `376f428` | 747 tests, 11 of them skipped, no failure |

**Not shown:**

- **S2 to S5 and harder work with a real model**, and how much the results vary.
- **Security of the change.** Nobody independent has attacked it. The second call in flight and the relay's handling of it need that most.
- **Several sessions at once** with this client. This was not run, because other timed measurements needed the workstation.
- **Other versions.** The vendor releases often. Tool names, the number of threads and the title call can change with each one.
- **The vendor's terms.** They are [open](grok-build-design-2026-12-23.md#7-decisions) for publishing results and for the name. The branch had therefore not been pushed on the date of this study.

## 8. What the next client can learn from this

1. **Check the client's needs against the limits first.** Threads, calls at the same time, and memory on a small task are quick to measure. They decided more about the cost of support than the protocol, which fitted at once.
2. **Ask how long the client waits, for each kind of call.** A background call can have much less patience than a real one.
3. **Provoke the slow case in the complete stack.** The recorder alone showed that the client gives up. Only the complete stack showed that the series then stopped.
4. **"Fails" and "is slow" are different findings.** With 64 processes the first study reported a failure. The task was solved, 45 s later.
