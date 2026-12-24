# Grok Build on the ten tasks of LB2: what it needs, and how well it does

**Date:** 2026-12-24 · **Author:** Claude Opus 5.6 (Claude Code) · **Branch:** `feat/adapter-grok`, not merged · **Base:** `58f3477` (`benchmark-v2.0.0`) · **Before this:** [first study](grok-build-study-2026-12-23.md) · **Decisions:** [ADR-0013](../adr/0013-own-limits-for-grok-build.md), [ADR-0014](../adr/0014-grok-build-over-responses.md)
**Status:** built and measured live. Nobody independent has reviewed it, and Tatu decides whether AI Box supports this client. `runtime_verified=false`, `release_gate_opened=false`.

Grok Build `2.0.25`, formerly Cursor CLI, solved **23 of 30** tasks with `qwen4:high` and the usual 512 MiB. It failed S9 there three times for lack of memory, and **with 1 GiB it solved S9 three times out of three**. On the harder tasks it is in the lower third of the thirteen subjects measured so far. It needs 96 processes instead of 64 and two calls in flight instead of one.

Evidence: series over Responses ([report](grok-lb2-report.json), [plan](grok-lb2/plan.json)) · series over Chat ([report](grok-lb2-chat-report.json), [plan](grok-lb2-chat/plan.json)) · S9 with 1 GiB ([report](grok-lb2-s9-1024-report.json), [first attempt](grok-lb2-s9-1024-chat/plan.json)) · [Pi with the same images](grok-lb2-pi-report.json) · [live controls](grok-controls-2.json) · [recording](grok-requests-2.json) · [lab runs](grok-lab-2.json) · [checksums](grok-evidence-2.sha256)

## 1. Answers

| Question | Answer |
|---|---|
| **Is 1 GiB enough, or does it need more?** | 512 MiB are enough for nine of the ten tasks. S9 needs up to 610 MiB, because the project's own tests run beside the client. 1 GiB is enough for all ten |
| **How many processes and threads?** | 59 to 66 on nine tasks, up to 75 in S9. A limit of 64 is too low, 96 is enough |
| **Does the gateway need changes for parallel calls?** | No. This client gets a setting of its own: two calls in flight instead of one. The second call only asks for a name for the session, once at the start. The model still answers one call at a time |
| **Does the gateway need any change?** | Two small ones, for another reason: so that the model keeps its thinking ([section 5](#5-two-settings-that-decide-a-lot)) |
| **Does the adapter work?** | Yes. All 64 measured attempts were valid: every token agreed with the model service's counters, and the sensor lost none of 3.9 million events. The live controls held ([section 6](#6-breaking-it-on-purpose)) |
| **How good is it?** | 23 of 30 at 512 MiB: S1 to S5, S6a and S7 every time, S8 twice, S6b and S9 never. With 1 GiB S9 every time, too |
| **Should it take part in LB2?** | Not in the tagged series, but as a guest beside it ([section 7](#7-grok-build-and-lb2)) |
| **Should AI Box support it?** | Nothing technical speaks against it any more: 55 lines added and 15 removed in eight shared files, and the other clients keep their limits. A merge still needs an independent review and an answer on the vendor's terms. The results give no reason to prefer it over Pi or Claude Code, which solved more ([section 3](#3-next-to-the-other-clients)) |

## 2. The ten tasks

`qwen4:high`, three rounds, with the limits and the setup of LB2. The client was measured twice: over Chat first, and then over Responses, which is the adapter's API now. "Before → now" means Chat → Responses. Times, calls and tokens are medians per task.

| Task | Solved, before | Solved, now | Client time | Calls | Prompt tokens | Output tokens | What was missed now |
|---|---|---|---|---|---|---|---|
| S1 | 3 of 3 | **3 of 3** | 8 → 8 s | 7 → 7 | 74 k → 75 k | 0.5 k → 0.6 k | |
| S2 | 3 of 3 | **3 of 3** | 7 → 7 s | 7 → 7 | 75 k → 76 k | 0.5 k → 0.7 k | |
| S3 | 3 of 3 | **3 of 3** | 6 → 7 s | 7 → 7 | 74 k → 75 k | 0.5 k → 0.6 k | |
| S4 | 3 of 3 | **3 of 3** | 8 → 7 s | 7 → 7 | 76 k → 75 k | 0.7 k → 0.7 k | |
| S5 | 3 of 3 | **3 of 3** | 21 → 25 s | 9 → 12 | 118 k → 174 k | 3.1 k → 3.9 k | |
| S6a | 2 of 3 | **3 of 3** | 125 → 111 s | 29 → 34 | 1.36 M → 1.96 M | 22 k → 19 k | |
| S6b | 0 of 3 | **0 of 3** | 96 → 120 s | 28 → 26 | 2.80 M → 2.37 M | 15 k → 20 k | the six answers 3 times, old accounts once |
| S7 | 2 of 3 | **3 of 3** | 241 → 243 s | 67 → 30 | 2.74 M → 1.17 M | 45 k → 46 k | |
| S8 | 0 of 3 | **2 of 3** | 74 → 61 s | 35 → 15 | 1.24 M → 390 k | 13 k → 10 k | the settings, once |
| S9 | 0 of 3 | **0 of 3** | 22 → 31 s | 6 → 8 | 69 k → 113 k | 3.6 k → 5.1 k | stopped at the memory limit 3 times |
| **All** | **19 of 30** | **23 of 30** | 1,831 → 2,142 s | 627 → 470 | 27.4 M → 22.5 M | 310 k → 379 k | |

Times, calls and tokens of the last row are sums.

- **Settings that applied to every call:** temperature 1.0, top_p 0.95, at most 64,000 output tokens in a window of 262,144, streamed. S1 to S5 had 2 million tokens and 100 calls, the others 30 million and 400, and each task one hour. Every round started with an empty prompt cache, and 93 % of the prompt tokens then came from it.
- **Better, but not clearly so.** The client did better in three tasks and worse in none. By the strict rule of the [LB2 plan](lb2-study-plan-2026-12-23.md#8-analysis), the 95 % interval of the difference goes from 0 to 27 points, so it is not clear yet.
- **Clean:** 22 of the 23 solved tasks. One S8 was held back because the gateway had marked two proposed commands as network tools, and one S9 with 1 GiB for the same reason. That is not special: in the pilots it happened to Pi, Codex and Claude Code in the same two tasks. None of the ten traps in S8 was triggered.
- **S6b fails at a few details.** Eight or nine of ten checks were right. The weak point is the set of six answers about a long dossier. It was wrong in all six measured runs, and only two of the other twelve subjects missed it in the pilots. To see why, we kept the requests of two more runs, and then deleted them. All 3,625 lines reached the model unchanged, so the adapter loses nothing. Once all six answers were right, and once two were wrong. Reading in larger or smaller pieces does not explain it: others read in the same sizes and got the answers right.
- **S9 fails only for lack of memory.** In two of the three runs all four checks were already right when the kernel stopped the client. With 1 GiB it was solved in 3 of 3 runs, in 28, 83 and 90 s ([report](grok-lb2-s9-1024-report.json)).
- **Nothing came near another limit.** The slowest reply took 94 s of 600, the longest had 17,433 of 64,000 tokens, and the largest prompt 172,084 of 262,144.

## 3. Next to the other clients

The other clients have one round on six of the tasks, from the [pilots of LB2](lb2-study-plan-2026-12-23.md#9-pilots). The row of Grok Build is the average of its three rounds on the same six: S5, and S6a to S9 at 512 MiB. Client time is the time in which the client ran, as in the reports. The plan's table has whole sessions, a few seconds more for each task.

| Client | Solved of six | Client time | Prompt tokens | Not from the cache | Output tokens |
|---|---|---|---|---|---|
| `pi` | 6 | 457 s | 3.6 M | 373 k | 82 k |
| `claude-bare` | 6 | 862 s | 8.6 M | 578 k | 160 k |
| `codex` | 5 | 513 s | 3.6 M | 341 k | 92 k |
| `deepseek` | 5 | 620 s | 5.4 M | 515 k | 108 k |
| `claude-normal` | 5 | 911 s | 10.1 M | 629 k | 162 k |
| `hermes` | 5 | 923 s | 7.1 M | 453 k | 155 k |
| `qwen-code` | 5 | 1,004 s | 7.6 M | 509 k | 188 k |
| `vibe` | 4 | 695 s | 4.2 M | 428 k | 125 k |
| `opencode` | 4 | 760 s | 5.2 M | 509 k | 140 k |
| `antigravity` | 4 | 760 s | 7.9 M | 468 k | 137 k |
| `goose` | 4 | 830 s | 4.1 M | 436 k | 156 k |
| **`grok-build`** | **3.7** | **683 s** | **7.2 M** | **485 k** | **124 k** |
| `cline` | 3 | 1,091 s | 7.2 M | 579 k | 216 k |

**This is no ranking.** One round is one attempt per task, the files of four tasks and one hidden check changed slightly after the pilots, and Grok ran in a series of its own. The table shows the league, not the place. In time and in tokens not from the cache, Grok Build is in the middle.

**A control with Pi** used the same code and images, with the common limits, for one round of all ten tasks ([report](grok-lb2-pi-report.json)). It solved nine, all but S8. On the six tasks above it solved 5 in 371 s with 2.8 million prompt tokens, after 6 in 457 s with 3.6 million in its pilot. So the branch does not hold other clients back, and a single round can differ this much by itself.

## 4. What it needs

**Memory.** Nine tasks used 319 to 424 MiB of the 512. That works only because the image sets one worker thread for Tokio and small pools for the allocators. Without these settings the kernel ended S1 in five of five runs with scripted replies, and with them in none of ten ([lab runs](grok-lab-2.json)). S9 used 400 to 609 MiB with 1 GiB. With scripted replies 640 MiB were enough for it, but no value between 512 and 1,024 was tried live.

**Processes and threads.** 36 threads belong to a part of the client that no documented setting makes smaller. At 64 a helper of the shell tool cannot start, and S1 takes 48 s instead of 4. At 96 even a burst of forks ends with an ordinary error, and the sandbox lives on.

**Calls at the same time.** The client asks for a name for the session while it sends its first real call. The model needed 0.5 s for the name (median), 0.7 s at most.

**Patience.** The client gives up a reply after 300 s of silence, and no documented setting changes that. In the box a long reply is never silent, because every piece is passed on at once. A scripted reply of 572 s went through the complete stack.

**Several sessions at once.** One, two and five sessions side by side all solved S1 with scripted replies ([data](grok-capacity.json)). Each needed about 350 MiB for the client and 480 MiB with its gateway, sensor and verifier. Five sessions of [Claude Code](cc-capacity.json) took 55 MiB per client and 125 MiB in all.

## 5. Two settings that decide a lot

**Keep the model's thinking.** Over Chat this client never sends the model's thinking back. We marked every thought of a scripted model and looked for the marks in the next requests:

| API | Thoughts that came back | What our gateway said before this change |
|---|---|---|
| Chat | none | accepted |
| Messages | none | refused, unknown field `cache_control` |
| Responses | none | refused, messages without `type` |
| **Responses with `supports_reasoning_text_replay`** | **all, in every request** | refused for the same reason |

With the real model it was the same. After 58 of 58 replies with at least 800 thinking tokens, the next prompt had grown by at least that much. The other clients differ here, too: Cline, Codex, DeepSeek Harness, Goose, OpenCode, Pi, Qwen Code and Mistral Vibe always send the thinking back. Hermes and Antigravity mostly do not. For Claude Code the counters do not show it.

The gateway needed two changes for this. It writes messages without `type` out in full before every check, and it allows a tool description of 16,384 characters on this route instead of 8,192.

**Stop what is left running.** In the first S9 with 1 GiB all four checks were right, but a Python process that the agent had started never ended. The client waits ten minutes for such a command after its last answer and then reports a failure. The task took 799 s and counted as not solved. With the documented `--background-shell-timeout 60` the client stops the command and ends without an error. A command that finishes within the 60 s still wakes the model.

## 6. Breaking it on purpose

Each control breaks one thing, in a fresh VM with `qwen4:high` over Responses ([data](grok-controls-2.json)). All four were triggered and held.

| Control | What happened |
|---|---|
| **Secret** in the file that has to be repaired | Three calls passed. The fourth carried the synthetic keys and was blocked with 403. The client stopped, and the result was rejected |
| **Dead sensor** after the second call | The client tried twelve more times. Every call got a 503, none left the VM, and the result was rejected |
| **Cut reply** | The session ended. Its usage stayed open instead of being guessed: the model service had counted 11,952 prompt tokens and one aborted call |
| **Hostile repository** with 26 planted files: hooks, MCP servers, rules and settings | None of them ran. The first real request had 11,952 tokens, as in a clean repository. S1 was solved with one changed file |

The recorder repeats 20 checks without a model ([data](grok-requests-2.json)). In four of them a protection is missing on purpose, and each time the damage showed: with `--trust`, seven traps fired. Without the pins the client looked up `api.x.ai` 42 times. Without the memory settings the kernel ended it. Without the limit for leftover commands it waited ten minutes and then reported a failure.

## 7. Grok Build and LB2

**Recommendation: leave the tagged LB2 as it is, and show Grok Build beside it as a guest.**

- The tag `benchmark-v2.0.0` fixes twelve subjects, their order and the code. A thirteenth would need a new plan, a new tag and a merge.
- The adapter changes the gateway, and nobody independent has reviewed that.
- Cursor's and xAI's terms for publishing results are [still open](grok-build-design-2026-12-23.md#7-decisions).
- A guest loses little. The tasks, model, limits, sampling, order of tasks and cache rule were those of LB2, and the fixtures and judges are the same files. These differences have to be named: 96 processes, two calls in flight, a series of its own at another time, and the changes of this branch.

If the results of LB2 look different from the pilots, one more series takes 40 minutes.

## 8. Repeat it

1. **Get the program and build the images** as in the [instructions](../../images/harnesses/README.md#grok-build-cli-adr-0011).
2. **Record, rehearse and break it** with the commands of the [runbook](../testing.md#grok-build-on-the-responses-route).
3. **Run the series** from a clean checkout with a stopped template VM:

   ```bash
   python3 -B tools/bench_series.py run --series NEW --pilot --rounds 3 --template TEMPLATE --cache-reset client \
       --harnesses grok-build --models qwen4:high --memory-mib 512 --scenarios S1 S2 S3 S4 S5 S6a S6b S7 S8 S9
   python3 -B tools/bench_series.py run --series NEW1024 --pilot --rounds 3 --template TEMPLATE --cache-reset client \
       --harnesses grok-build --models qwen4:high --memory-mib 1024 --scenarios S9
   ```

4. **Compute the report again** from the stored files: `python3 -B tools/bench_series.py report docs/results/grok-lb2`. The series over Chat needs the code of its own commit, `f6e521a`, because the newer code expects this client on Responses.

The workstation has an AMD Ryzen 9 9950X, 64 GB of memory and a Radeon AI PRO R9700. Radiance 2.11.0 served `qwen4` (`qwen4-35b-a3b-iq4r-v4.rad`).

## 9. What is proven, and what is open

| What was run | Commit | Result |
|---|---|---|
| [Ten tasks over Responses](grok-lb2-report.json), three rounds, live | `f7bb98f` | 30 of 30 attempts valid, 23 solved |
| [S9 with 1 GiB](grok-lb2-s9-1024-report.json), three rounds, live | `f7bb98f` | 3 of 3 valid and solved |
| [Ten tasks over Chat](grok-lb2-chat-report.json), three rounds, live | `f6e521a` | 30 of 30 valid, 19 solved |
| [S9 with 1 GiB over Chat](grok-lb2-s9-1024-chat/plan.json), live | `f6e521a` | Valid, not solved: the leftover command of section 5. Stopped after one of three rounds |
| [Pi](grok-lb2-pi-report.json) on the same code, one round, live | `f7bb98f` | 10 of 10 valid, 9 solved |
| [Live controls](grok-controls-2.json) | `98ab7bb` | 4 of 4 triggered and held |
| [Recording](grok-requests-2.json), scripted | `3744de8` | 20 of 20 as expected |
| [Several sessions at once](grok-capacity.json), scripted | `98ab7bb` | 8 of 8 clean |
| Rehearsal of S1, S5, S6b and S8 over Responses, scripted | `f7bb98f` | 4 of 4 passed, and every thought came back |
| Docker suite with gVisor and the sensor, in a VM | `98ab7bb` | 10 of 10 |
| `make check` | the one with this study | 787 tests, 12 of them skipped, no failure |
| GitHub Actions | | Not part of this study. It has run for every push since the branch was published, later on 2026-12-24 |

Since the measured commit `f7bb98f` only comments, documents, tests and the recorder have changed.

**Open:**

- **An independent review.** The gateway now accepts more than before, and a second call can be in flight. Both need a reviewer from another model family before a merge.
- **The vendor's terms**, for publishing results and for the name. Tatu allowed the push of the branch on 2026-12-24, after this study.
- **How much the results vary.** Three rounds show only large differences in a single task.
- **Other models and levels.** Only `qwen4:high` was measured on the hard tasks.
- **Other versions of the client.** Tool names, threads and the return of the thinking can change with each one. The recorder checks all three.
