# LB3: which local model does the most with the same coding agent? Study plan

**Written before the measurement.** Date: 2026-12-27 · Author: Claude Opus 5.6 (Claude Code) · Owner: Tatu · Decisions: [ADR-0013](../adr/0013-sampling-per-model.md), [ADR-0014](../adr/0014-keep-what-the-agent-wrote.md), [ADR-0015](../adr/0015-whole-window-for-pi.md)
**Status:** draft. The pilot is open, and there is no measured result. The tag `benchmark-v3.0.0` freezes this page. What changes after that goes under [Deviations](#12-deviations), with the reason. `runtime_verified=false`, `release_gate_opened=false`.

## 1. Question

LB2 gave twelve agents the same model. LB3 gives one agent, Pi, seven local models with their thinking levels: the same tasks, the same sandbox, 22 combinations.

1. **Skill:** how many tasks does each model solve, and where does it fail?
2. **Cost:** what does a solved task cost in time, tokens and energy?
3. **Thinking:** what does a higher level cost, and does it solve more?
4. **Two files:** does the newer file of Qwen4 differ from the older one?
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
| Model service | Radiance 2.13.0. Each model is served as Tatu uses it, with its own way of drafting tokens. That changes the speed, so times compare models as they are served here. |
| Agent | Pi 1.10.0 with four tools. Its automatic summary is off. |
| Sampling | All seven values of the model with every request, checked call by call |
| One reply | Up to what the window of 262,144 tokens leaves, thinking included, and one hour |
| One task | Six hours and 30,000,000 tokens. 100 calls in S1 to S5, 400 in S6a to S9. |
| VM | One fresh Incus VM for each round, **no network device**, template `agent-sandbox-lb3-01`, image tree `b50d7337fc0a692651e7b19a2cdde3e06eec6314` |
| Sandbox, verifier | As in [LB2](lb2-study-plan-2026-12-23.md#3-setup): gVisor with its syscall sensor, 512 MiB, 2 processors |

## 4. Tasks

The ten tasks of [LB2](lb2-study-plan-2026-12-23.md#4-tasks), unchanged: S1 to S5 are easy, S6a to S9 are hard. **Solved** and **clean** mean the same as there.

## 5. Order and cache

- **Size.** 22 combinations × 10 tasks × 3 rounds = **660 tasks**.
- **Order.** All 22 combinations run S1, then all run S2, and so on. The models take turns, and each round starts with another one. A slow change of the computer therefore hits all of them alike.
- **Cache.** The model is loaded afresh before every task, so each task starts with an empty cache.
- **Invalid attempts.** Platform and protocol problems are repeated, at most twice, and stay listed. An attempt also counts as invalid if the service had a smaller window or cut replies. `judge()` in [bench_series.py](../../tools/bench_series.py) decides from the evidence, never a person.
- **Limits count.** A task that reaches a limit is not solved. The study lists each one, because a limit is a decision of ours and not a property of the model.

## 6. What we measure

Everything that [LB2](lb2-study-plan-2026-12-23.md#6-what-we-measure) measured, and three things it could not: the files that the agent wrote, the values that a failed check returned, and the agent's own exit code. For question 5 the study reports for every combination the longest reply, the largest prompt, and how many replies are longer than 16,000, 32,000 and 64,000 tokens.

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
| `probe` for every model | The service accepts each level and sampling, allows the whole window and output, and empties the cache with a fresh load | Done for six models. `muse15` had a cap on its output then. Tatu's configuration no longer has it, and the check has to be repeated. |
| All 22 combinations on S1, scripted replies | Order, sampling and evidence of the series | Done for all but the newer file of Qwen4, which ran at one level only |
| **All 22 combinations on S1, real models** | The service understands the tool calls of every model. `inkling`, `muse15`, `mistral-5-nano` and `swift-qwen4-df2` have never worked in the box with real replies. | **Open.** It has to pass before the tag. |

Pilots are never mixed with the series.

## 10. What can go wrong

The risks of [LB2](lb2-study-plan-2026-12-23.md#10-what-can-go-wrong) stay. New ones:

| Risk | What we do | What remains |
|---|---|---|
| A model thinks for hours | One hour per reply and six per task | A round can take much longer than expected |
| The service answers differently from what it was asked | The sampling, the window and the cap on the output are checked with every attempt | A fault that it does not report |
| The virtual machine service stops. It crashed once while this version was tested. | The same command continues after the last finished task. It names the VM that has to be deleted first. | Lost time |
| Models differ in how they draft tokens and in how much of them lies in the slower main memory | Solved tasks and tokens do not depend on it | Times and energy hold for this computer and these settings only |

## 11. How to run it

Tatu publishes the tag and starts the series. The commands are in [Live series, LB3](../testing.md#lb3). Expect about 18 hours if the other models write as much as Qwen4 did in LB2, and 30 if they write twice as much. This is a rough estimate from short tests.

## 12. Deviations

None yet.
