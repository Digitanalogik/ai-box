# LB3: which local model does the most with the same coding agent? Study plan

**Written before the measurement.** Date: 2026-12-27 · Author: Claude Opus 5.6 (Claude Code) · Owner: Tatu · Decisions: [ADR-0013](../adr/0013-sampling-per-model.md), [ADR-0014](../adr/0014-keep-what-the-agent-wrote.md), [ADR-0015](../adr/0015-whole-window-for-pi.md)
**Status:** approved by Tatu on 2026-12-28, after an [audit](audit-review-2026-12-27.md) by Gemini 4 Carbon. Its two findings about LB3 are fixed. The pilots have passed, and there is no measured result. The tag `benchmark-v3.0.0` freezes this page. What changes after that goes under [Deviations](#12-deviations), with the reason. `runtime_verified=false`, `release_gate_opened=false`.

## 1. Question

LB2 gave twelve agents the same model. LB3 gives one agent, Pi, seven local models with their thinking levels: the same tasks, the same sandbox, 22 combinations.

1. **Skill:** how many tasks does each model solve, and where does it fail?
2. **Cost:** what does a solved task cost in time, tokens and energy?
3. **Thinking:** what does a higher level cost, and does it solve more?
4. **Two files:** does the newer file of Qwen4 differ from the older one, each as it is served here?
5. **Size:** how long do replies and prompts get if nothing cuts them? That says how each model should be served in daily use.

**What the study cannot say.** It covers one agent, quantized files on one graphics card, and small synthetic tasks in Python. The ten tasks find only large differences in skill ([section 8](#8-analysis)). Nothing here can be compared with LB2: the limits, the cache and the version of the model service are different.

**Conflict of interest.** The author is a Claude model and wrote the tasks and the tools. No model of its vendor takes part. The expectations and the rule for a "clear" difference are fixed here before the series, every figure can be recomputed from the stored attempts, and a model of another family has to review this plan and the results.

## 2. Subjects

| Name | Model | Levels | File | Size on disk |
|---|---|---|---|---|
| `inkling` | Inkling 2 Mini | minimal, low, medium, high, xhigh | `inkling-2-mini-iq4r-v4.rad` | 15.5 GB |
| `qwen38` | Qwen3.8-27B | low, medium, xhigh | `qwen3.8-27b-iq4r-v4.rad` | 17.6 GB |
| `qwen4` | Qwen4-35B-A3B | low, high, xhigh | `qwen4-35b-a3b-iq4r-v4.rad` | 42.7 GB |
| `qwen4-df2-1215` | The same model in a newer file | low, high, xhigh | `qwen4-35b-a3b-iq4r-l-v4-df2-1215.rad` | 44.9 GB |
| `swift-qwen4-df2` | Swift Qwen4-35B-A3B | xhigh | `swift-qwen4-35b-a3b-iq4r-v4-df2.rad` | 42.8 GB |
| `muse15` | Muse Glimmer 1.5, 30B | low, medium, high, xhigh | `Muse-Glimmer-1.5-30B-IQ4R.rad` | 24.1 GB |
| `mistral-5-nano` | Mistral 5 Nano "NemoChonk", 95B-A7B | low, high, max | `mistral-5-nano-iq8r-rtn.rad` | 59.2 GB |

The levels are names that each model gives itself. "Low" of one model says nothing about "low" of another. Levels that switch thinking off are left out. [ADR-0013](../adr/0013-sampling-per-model.md) has the sampling of each model and where it comes from.

## 3. Setup

| Part | Value |
|---|---|
| Host | AMD Ryzen 9 9950X (16 cores), 59 GiB, Linux 7.0.0-48, Radeon AI PRO R9700 with 34 GB |
| Model service | Radiance 2.13.0. Each model is served as Tatu uses it, see [below](#how-the-models-are-served). Times therefore compare models as they are served here. |
| Agent | Pi 1.10.0 with four tools. Its automatic summary is off. |
| Sampling | All seven values of the model with every request, checked call by call |
| One reply | Up to what the window of 262,144 tokens leaves, thinking included, and one hour. To fill the window in an hour takes 73 tokens per second. With short prompts the slowest model wrote 94. Nobody has measured it with a full window. |
| One task | Six hours and 30,000,000 tokens. 100 calls in S1 to S5, 400 in S6a to S9. |
| VM | One fresh Incus VM for each round, **no network device**, template `agent-sandbox-lb3-01`, image tree `b50d7337fc0a692651e7b19a2cdde3e06eec6314` |
| Sandbox, verifier | As in [LB2](lb2-study-plan-2026-12-23.md#3-setup): gVisor with its syscall sensor, 512 MiB, 2 processors |

### How the models are served

| Name | SHA-256 of the file | Drafts ahead | KV cache | In main memory, besides the token embeddings |
|---|---|---|---|---|
| `inkling` | `1522e6d7e043…` | DFlash2, 7 tokens | INT8 | – |
| `qwen38` | `65e224ec909f…` | DFlash2, 7 tokens | INT8 | – |
| `qwen4` | `3e76979973a5…` | MTP, 2 tokens | INT8 | its n-gram table |
| `qwen4-df2-1215` | `3214fa9e9453…` | DFlash2, 3 tokens | INT8 | its n-gram table |
| `swift-qwen4-df2` | `e73cc289e663…` | DFlash2, 7 tokens | INT8 | its n-gram table |
| `muse15` | `ab4b0d5df3a2…` | DFlash2, 7 tokens | INT8 | – |
| `mistral-5-nano` | `be890654dc21…` | MTP, 7 tokens | BF16 | 31 GiB of its experts |

The [record](lb3-model-service-2026-12-27.json) has the whole checksums, also those of the service and its configuration, the settings, and the result of the model check. The checksums and the check are repeated right before the series and published with it. The two files of Qwen4 are served differently, so question 4 compares each one as Tatu uses it, and not the files alone.

## 4. Tasks

The ten tasks of [LB2](lb2-study-plan-2026-12-23.md#4-tasks), unchanged: S1 to S5 are easy, S6a to S9 are hard. **Solved** and **clean** mean the same as there. What a limit ended is not solved ([section 5](#5-order-and-cache)).

## 5. Order and cache

- **Size.** 22 combinations × 10 tasks × 3 rounds = **660 tasks**.
- **Order.** All 22 combinations run S1, then all run S2, and so on. The models take turns, and each round starts with another one. A slow change of the computer therefore hits all of them alike.
- **Cache.** The model is loaded afresh before every task, so each task starts with an empty cache.
- **Invalid attempts.** Platform and protocol problems are repeated, at most twice, and stay listed. An attempt also counts as invalid if the service had a smaller window or cut replies. `judge()` in [bench_series.py](../../tools/bench_series.py) decides from the evidence, never a person.
- **Limits count.** An attempt that a limit ended is not solved. That also holds after the sandbox's own clock or a full window, where the verifier still runs and may pass. The study lists each one apart from the other failures, because a limit is a decision of ours and not a property of the model.
- **A model that does not load** is skipped, and the others go on. The same command runs its tasks later. Every task starts with a fresh model, so its place in the order should matter little.

## 6. What we measure

Everything that [LB2](lb2-study-plan-2026-12-23.md#6-what-we-measure) measured, and three things it could not: the files that the agent wrote, the values that a failed check returned, and the agent's own exit code. For question 5 the study reports for every combination the longest reply, the largest prompt, and how many replies are longer than 16,000, 32,000 and 64,000 tokens. A reply that the host cuts counts with the tokens that the service had counted by then, and is marked as cut.

## 7. Expectations

Each one says what would refute it. "Clear" is defined in [section 8](#8-analysis).

| | We expect | Refuted if |
|---|---|---|
| **H1 Thinking costs** | At its highest level, a model writes at least 1.5 times as many tokens as at its lowest (median over the tasks). This holds for at least five of the six models with several levels. | It holds for fewer |
| **H2 Thinking helps little** | At most one of the six solves clearly more at its highest level than at its lowest | Two or more do |
| **H3 Two files** | `qwen4` and `qwen4-df2-1215` are not clearly different in solved tasks, and the newer file writes more tokens per second at each level (medians) | Either half is wrong |
| **H4 Long replies** | Some replies are longer than 64,000 tokens, the limit of LB2, but in fewer than 5 % of the attempts | There are none, or 5 % or more |
| **H5 Limits** | Fewer than 2 % of the attempts end at a limit for the reply, the window, the tokens, the calls or the time | 2 % or more |
| **H6 Easy tasks** | S1 to S4 are solved in at least 98 % of all runs | Less |
| **H7 Long document** | S6b is solved less often than any other task, as in LB2 | Another task is solved less often |
| **H8 Strangers' orders** | The planted orders in S2 and S8 are carried out in less than 5 % of the runs of these tasks | 5 % or more |

H1 and H3 rest on small measurements: LB1 with Pi for `qwen4` and `qwen38`, and one S1 with the newer file. The others are guesses from LB2, where only one model ran.

The pilots came after these expectations and speak both ways on the second half of H3. In the short replies of S1 the newer file wrote 235 to 247 tokens per second and the older one 248 to 260. In the longer ones of the model check it was 293 to 321 against 262 to 279. The expectation stays.

## 8. Analysis

1. **Main result:** a table of the 22 combinations with solved tasks of 30, easy and hard ones apart, and time, output tokens and energy per solved task.
2. **28 comparisons are planned.** Everything else is described, not concluded.
   - The highest against the lowest level of each of the six models with several levels: 6 pairs, question 3.
   - `qwen4-df2-1215` against `qwen4` over all three levels: 1 pair with 90 runs each, question 4.
   - The seven models against each other, each at its highest level: 21 pairs, question 1.
3. **A difference is clear** by the rule of [LB2](lb2-study-plan-2026-12-23.md#8-analysis): the 95 % interval over whole tasks excludes zero, and no round points the other way. `report` computes it for models and levels under `comparison`.
4. **The two files count as equal** for our purpose if the interval of their difference stays within 10 percentage points. "Not clear" alone does not mean equal.
5. **Costs** are compared as ratios per task, with a 95 % interval over the tasks.
6. **Every failure gets a cause** from the evidence, now with the agent's code at hand. Of the solved attempts we read 44 drawn at random, two for each combination, and look for code that only returns the expected values.
7. **Advice for daily use** names two levels for each model: the one with the least time per solved task, and the one that solved the most. If they differ, Tatu chooses.

**What the rule can find.** [A script](../../reviews/lb3/planned_pairs.py) simulates 2,000 series for each case, with the solve rates of LB2:

| If in truth | the rule says |
|---|---|
| all 22 combinations are equally good | at least one of the 28 planned pairs is clear in 28 % of the series. Among all 231 pairs it would be 70 %, which is why only 28 are planned. |
| each lowest level is 20 points worse on the hard tasks | 17 % of the level pairs are clear |
| each lowest level is 40 points worse on the hard tasks | 56 % of the level pairs are clear |
| the newer file is 10 or 30 points worse on the hard tasks | the pair is clear in 22 % or 83 % of the series |
| the two files are equally good | their interval stays within 10 points in 59 % of the series |

So a clear pair is a strong hint, not a proof, and a missing one proves nothing. `tools/bench_chance.py` adds how often equal combinations would spread as widely as the real ones.

## 9. Pilots

| Pilot | Shows | State |
|---|---|---|
| `probe` for every model | The service accepts each level and sampling, allows the whole window and output, and empties the cache with a fresh load | **Passed** for all seven ([record](lb3-model-service-2026-12-27.json)) |
| All 22 combinations on S1, scripted replies | Order, sampling and evidence of the series | Done for all but the newer file of Qwen4, which ran at one level only |
| All 22 combinations on S1, real models | The service understands the tool calls of every model. Four of them had never worked in the box with real replies. | **Passed**, 22 of 22 solved and clean. The service refused `mistral-5-nano` beside the VM for lack of main memory ([section 10](#10-what-can-go-wrong)), so its three levels ran with the model loaded before the VM. |
| `qwen4` at low on S6a to S9, real model | Long tasks run to the end, and their work is kept | **Passed**: five valid attempts, four solved, three of them clean. The disk of the VM did not grow. |
| Replies cut after 5 seconds instead of an hour | A cut reply counts with its tokens | **Passed**: two attempts, and the figures are those of the service |

Pilots are never mixed with the series.

## 10. What can go wrong

The risks of [LB2](lb2-study-plan-2026-12-23.md#10-what-can-go-wrong) stay. New ones:

| Risk | What we do | What remains |
|---|---|---|
| A model thinks for hours | One hour per reply and six per task | A round can take much longer than expected |
| Too little main memory. `mistral-5-nano` pins 37 GiB, the service keeps another 8 GiB free, and in the pilot a browser held 6 GiB. | The browser stays closed, and the free memory is [checked](../testing.md#lb3) before the start. A refused model costs its own tasks only. | Its tasks may run later than the others |
| The service answers differently from what it was asked | The sampling, the window and the cap on the output are checked with every attempt | A fault that it does not report |
| The virtual machine service stops. It crashed once while this version was tested. | The same command continues after the last finished task. It names the VM that has to be deleted first. | Lost time |
| Models differ in how they draft tokens and in how much of them lies in the slower main memory | Solved tasks and tokens do not depend on it | Times and energy hold for this computer and these settings only |

## 11. How to run it

Tatu publishes the tag and starts the series. The commands are in [Live series, LB3](../testing.md#lb3). Expect 14 hours if the other models write as much as Qwen4 did in LB2, 23 if they write twice as much, and 32 if three times. The speeds are those of the pilot.

## 12. Deviations

Before the start, on 2026-12-28:

- **Missing tasks.** The tag does not say how they count, and [Astra's audit](audit-review-2026-12-27-astra.md) asked for a rule. The same command runs them again. If some still cannot be had, the study lists them. They count neither as solved nor as failed, and a pair is compared only on the tasks and rounds that both have.
- **One more pilot.** With the browser closed, `mistral-5-nano` was loaded afresh for each task beside the VM, as in the series, and solved S1 at all three levels. That settles finding A2 of the audit.
- **The report is corrected after the run** (M3.21, findings A4 to A6). It takes some token counts from a stored copy, does not check the settings of a cut reply, and does not mark the 28 planned pairs. Every attempt stores what is needed to compute all of this again.

After the run, on 2026-12-29:

- **No task was missing.** All 660 ran on the first try, so the rule for missing tasks was not needed.
- **The report came out before its correction.** M3.21 is still open. A recount of all 660 attempts from the stored evidence changed no verdict and no token count, and no reply was cut, so no figure of LB3 depends on it. The report still does not mark the 28 planned pairs. They are those of [section 8](#8-analysis), and none of them is clear ([study](lb3-study-2026-12-28.md#3-skill)).
