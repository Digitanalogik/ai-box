# Cloud models in AI Box Research Study

**Date:** 2026-12-28 · **Author:** Claude Opus 5.6 · **Base:** `8016cb9`
**Status:** kept for later. Nothing is implemented, no cloud model was called, and no work is planned from it. Tatu decided on 2026-12-28 to keep the knowledge in this project and to start no new benchmark tasks or experiments now. ChatGPT 6.3 Astra read an earlier version and recalculated its figures ([section 10](#10-review)). `runtime_verified=false`, `release_gate_opened=false`.

AI Box runs only local models. Tatu asked what it would take to add cloud models: open-weight ones through [OpenRouter](https://openrouter.ai/docs/guides/routing/provider-selection.md), or the vendors' own clients with their own models, by subscription or API key. This study answers that, and says what it showed about AI Box itself on the way.

**Conflict of interest.** The author is a Claude model, and Claude Code is one of the clients concerned.

## 1. Answer

**Recommendation: stay local for now.** AI Box can compare clients with the same model, on the same hardware, under the same policy and with detailed telemetry. Many questions are still open there. Cloud models would add keys that spend money, services that change without notice, and data that leaves the workstation. Astra recommends the same.

If that changes one day, this holds:

1. **The box can stay as it is.** The VM needs no network device. The host relay gets a second destination and keeps the real key (F6).
2. **Evidence is the hard part, not the connection.** A throwaway sketch of 176 added lines solved S1 against a stand-in for OpenRouter. It also settled a call whose receipt named another model (F6).
3. **Each vendor's API is a contract of its own.** With today's settings, Anthropic would refuse the first request as Opus 5.6, because the gateway adds the sampling of Qwen4 (F12).
4. **The secret scan comes first (M3.8).** It concerns local runs too. With a cloud model its gaps would lead out of the workstation (F9).
5. **Subscriptions do not fit into the box.** They put a real login next to the agent, which breaks I1 (F5).

Two results matter now, without any cloud model:

6. **Harder tasks (M3.37) would teach more than stronger models.** LB2's clients solved S1 to S5 in 179 of 180 runs. [Section 7](#7-harder-tasks-m337) says what a new set of tasks needs, and that our rule for a "clear" difference raises too many false alarms.
7. **AI Box needs a reader from outside.** So far its owner and AI models have reviewed it, and each of those models comes from a vendor with a client in the test.

## 2. Where AI Box stands

A snapshot of `8016cb9`, seen from the question about cloud models.

| Part | State | Why |
|---|---|---|
| Isolation | Strong | No network device, gVisor around the agent, checks from outside before the key. The [audit](audit-review-2026-12-27.md) rated it strong. The tasks so far were harmless, so resistance to a real attack is [not proven](../../SECURITY.md#not-proven). |
| Requests and budgets | Strong | Requests are rebuilt from known fields, and tokens are reserved first. Usage matched Radiance's counters in all 945 runs before LB2, and none of the 396 attempts of LB2 was invalid. |
| Judging solutions | Strong | Hidden checks run in a second container, and the expected values never enter it. |
| Evidence and method | Strong | LB2 and LB3 were planned in writing first. A series runs from a tag, its figures can be recomputed, and LB2 lists [its own mistakes](lb2-study-2026-12-24.md#what-we-got-wrong). |
| Comparing costs | Strong | Time, tokens and memory differ by factors of 2 to 5, and [chance does not explain that](lb2-study-2026-12-24.md#4-time-turns-and-tokens). |
| Comparing skill | Gap | Chance can explain the 24 to 30 solved tasks of LB2 (F1), and S9 mostly shows how much memory a client needs. LB3 uses the same ten tasks, and [its plan](lb3-study-plan-2026-12-27.md#1-question) says that they find only large differences. |
| Secret scan | Gap | Four known ways to split a secret get past it (F9). None of this shows that a real key has leaked. Waiting for LB3 with the repair is reasonable as long as models run locally. |
| Cloud models | Missing | Relay, judge, sampling and base policy all assume one local service (F7, F12). |
| Outside review | Missing | Claude, GPT, Gemini and Qwen build and review AI Box, and it tests the clients of all four vendors. One person signs everything off. |
| Reach | Limited | Ten made-up tasks in Python, one workstation, one model service, and agents that cannot ask back. Nothing shows yet how results carry over to real projects. |
| Code | Limited | The 816 tests run without a failure. Three modules have about 2,500 lines each, and [about 4,000 lines](project-review-2026-12-22.md#the-scope-of-p25) are waiting for P2.5. |
| Workstation | Limited | Every program of the operator can read the provider key (C3), and the model service listens on all interfaces (C9). Both matter more once a key can spend money. |

**Found on the way (M3.41):** the README promises tests without Docker, but one test stops with an error if the computer has no Docker socket. `BenchmarkResponsesLimitTests` in `tests/test_orchestrator_driver.py` creates a `DockerOrchestrator()`, which looks for one. Astra got the same result.

## 3. Findings

*Tested* means: with the real clients and the real code of AI Box against scripted stand-ins, never against a real service. The [scripts](../../reviews/cloud-models/README.md) repeat every tested finding.

| | Finding | What follows | Basis |
|---|---|---|---|
| **F1** | The ten tasks hardly separate good clients. LB2's twelve subjects solved 24 to 30 of 30: S1 to S5 in 179 of 180 runs, the five hard tasks in 137 of 180. | Strong cloud models may all land near 30. | LB2 data |
| **F2** | Tasks and checks work without the box. All ten fail as given and pass when solved. | A native runner can import them where they are. | Tested |
| **F3** | A native run could fill 39 of the 48 columns of LB2's `attempts.csv`. No native run has done it yet. | Record for each client where a figure comes from. | Code |
| **F4** | Claude Code and Codex report their own tokens correctly in scripted runs. The telemetry of Codex reports the end of each call twice. | Good enough for a pilot. It stays the client's word (I2). | Tested |
| **F5** | A subscription puts a real login next to the agent. `claude` and `codex` send the account token themselves. | It breaks I1 in the box. | Tested |
| **F6** | Cloud support belongs in the host relay. With the sketch, runs stopped at a cut reply, an empty account and a planted secret. But it accepted a receipt for another model, a receipt for another call, and a missing price when the balance came late. | The connection is easy. The rules for receipts are the real work. | Tested |
| **F7** | Today's judge accepts only Radiance. A cloud run that solved its task is `invalid` for five reasons. | The judge needs rules for cloud receipts before any result counts. | Tested |
| **F8** | A vendor's model name can turn a client into another agent. As `gpt-6.3-astra`, Codex gets a script tool and sub-agents. | Compare pairs of client and model. The Codex of LB2 is not Codex with Astra. | Tested |
| **F9** | The secret scan still misses all five examples of the [audit](audit-review-2026-12-27.md). | M3.8 comes before every cloud route. | Tested |
| **F10** | The token budget is no spending limit. The 30 million tokens of a task cost $120 as input to Opus 5.6, or $600 as output. | Runs and keys need limits in dollars. | Calculated |
| **F11** | Nobody can prove which model file a cloud service ran. Its energy is unknown, and its speed depends on the provider. | A cloud series stands alone, and one model has to run in both places. | Documents |
| **F12** | The gateway gives every model it does not know the sampling of Qwen4. [Anthropic refuses these values](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration) for Opus 5.6. Without them S1 is solved. An entry in `MODELS` without values stops the gateway with a `KeyError`. | Each vendor needs its own list of fields and values. | Tested |
| **F13** | By default an agent can read the login beside it. Settings of Claude Code and Codex hide it, and S1 is still solved. | Nobody has attacked it yet. | Tested |
| **F14** | With default permissions a native client fails quietly. Claude Code and Codex end with exit code 0 and an unsolved task. Google [documents the same](https://antigravity.google/docs/cli/headless/) for Antigravity. | Never take the exit code for a result. | Tested |
| **F15** | The solutions of S5 to S9 are public, in `tests/s5_reference.py` and `tests/hard_reference.py`. | A model with web search could look them up. | Code |
| **F16** | Pi's limit for one reply has changed ([ADR-0015](../adr/0015-whole-window-for-pi.md)). The judge now refuses the 64,000 tokens of LB2. | Both sides of a comparison need the same rule. | Tested |

A network device in the VM is not needed, and neither is a fork: at least five open rows (M3.8, M3.21, M3.23, M3.25 and M3.26) change the same files, so a fork would need each of them twice. The `cloud` entry in `gateway/config.json` does not help: it needs a network device and the real key in the VM, and its second request fails. A local proxy that poses as Radiance would be worse, because the records would call a cloud run local and settled.

## 4. Cloud models through the relay

Sections 4 to 6 keep plans that nobody works on. Other texts about this study call them M3.39, M3.40 and M3.38. The [roadmap](../ROADMAP.md) has no rows for them, and these three numbers are not used for anything else.

```text
      VM without a network device                          Workstation
client ---> gateway === Unix socket, Incus session ===> host relay ---> Radiance, the only destination today
                                                                   \--> one cloud service for each series (new),
                                                                        with a receipt for every call
```

Seven steps would lead there, and each one can stop the work:

1. **Decide.** An ADR allows cloud models for made-up tasks, named by the operator for each run. The base policy stays `local-only`.
2. **Prepare.** M3.8 is closed, the relay has its own file (M3.26, after P2.5), and other programs cannot read the key (C3).
3. **Teach the judge first.** The rules below become code on top of M3.21, with the wrong receipts of this study as tests.
4. **Probe.** A few calls without a client or a workspace show the real format and how late a receipt comes. They are not scored.
5. **One S1** in which every call matches its receipt. Read it before the next run.
6. **Control pair.** Pi with Qwen4 on AIZEN and at one provider, with the same settings on both sides.
7. **Then another model.** Tatu named DeepSeek V4.1 Flash, with Pi and with DeepSeek Harness.

| Part | Rule |
|---|---|
| Choice | The operator names the cloud model for each run. A failed local model never leads to a cloud model (I6). |
| Data | Only made-up tasks from a list of checksums. `data_class` does not say today whether a workspace may leave the host, so that needs a field of its own. |
| Key | On the host, one for each series. Its limit, expiry and reset are checked before the first call. |
| Provider | One endpoint by its full name, such as `deepinfra/fp4`. [No fallback](https://openrouter.ai/docs/guides/routing/provider-selection.md), no training on the data, a price ceiling. |
| Request | A list of allowed fields and values for each vendor and API version (F12). What leaves the host is recorded. |
| Reply length | The same rule on both sides of a comparison (F16) |
| Thinking | Only formats that were seen to be plain text. The secret scan cannot read encrypted thinking, and a summary is not the original. Either one stops the run. |
| Sending | One attempt for each call, no automatic repeat at first. Every call that could be billed has a reservation. |
| Receipt | Model, call ID, provider, tokens, price and ending have to match for each call. If one is wrong or missing, the call stays open and the next one is not sent. The call ID is stored as soon as it appears. |
| Result | Task, evidence and bill are judged apart. A failed task can still be billed in full. |

What we know about the services, on 2026-12-28:

- **Qwen4 is similar in both places, not identical.** AIZEN's file and [DeepInfra's endpoint](https://openrouter.ai/api/v1/models/qwen/qwen4-35b-a3b/endpoints) both name 4 bits, but in different formats. A control pair compares two whole services.
- **DeepSeek needs the exact build and precision.** `deepseek/deepseek-v4.1-flash` is still the [version of September](https://openrouter.ai/deepseek/deepseek-v4.1-flash). The build of 14 December, made for coding agents, is `deepseek/deepseek-v4.1-flash-1214`. Of about [70 endpoints](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash-1214/endpoints) nine run 4 bits and 29 do not say. `deepinfra/fp8` is one with 8. The [model card](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214) names 1.0 for temperature and `top_p`. The sketch needed one more line for it and solved S1, with two tool calls in one reply.
- **30 tasks cost little with open-weight models.** At the token counts of LB2, with and without cached prompts: $0.19 to $0.62 for Pi with Qwen4, $0.21 to $0.93 for Pi with DeepSeek, $0.27 to $1.55 for DeepSeek Harness. LB3 will show how long replies get without the old limit, so calculate again after it.
- **Zero retention is set twice,** in the request and [in the account](https://openrouter.ai/docs/guides/features/zdr.md). Processing inside the EU needs a [business plan](https://openrouter.ai/docs/guides/routing/provider-selection.md).
- **A stop does not always stop the bill.** [Some providers keep generating](https://openrouter.ai/docs/api/reference/streaming.md) after the connection closes. DeepInfra stops.

## 5. Vendor clients in the box

This needs the relay of section 4 with each vendor's own address, headers and key. Each vendor is a slice of its own, and another model family attacks what it opens in the gateway.

| Client and model | Missing today | 30 tasks, cached / not cached |
|---|---|---|
| Claude Code 2.1.355, Opus 5.6 | Anthropic's sampling rule (F12), the field `cache_control`, and the model name. Without the fixed sampling, S1 ran through the real gateway. | $24 to $28 / $96 to $133 |
| Antigravity 1.6.2, Gemini 4 Neon | Google's own stream instead of the translation for Radiance, not tested. The gateway refuses a thinking signature over 16,384 characters, while [Google names no fixed size](https://docs.cloud.google.com/gemini/platform/models/capabilities/thinking/thought-signatures). | $16 / $96 |
| Codex 0.179.0, GPT-6.3 Astra | In the gateway `additional_tools`, custom tools with their calls and results, and `reasoning.context`. In the image the helper `codex-code-mode-host`, without which the task fails with exit code 0. | $31 / $118 |

The costs are the token counts of LB2 for the same client, at list prices per million tokens in and out of $4 and $20 for Opus, $3 and $15 for Neon, and $8 and $40 for Astra. A new model may need clearly more or fewer.

## 6. Private pilot outside the box

The question: do the vendors' own products already solve everything? Outside the box, a subscription can answer it without an API key. Tatu wants no new benchmark runs now, and [AGENTS.md](../../AGENTS.md#4-how-we-work) and [SECURITY.md](../../SECURITY.md#3-what-may-run-where) allow real clients only in the box. So it would need his written exception, and a named decision that depends on the answer. The rules are kept here:

1. **Place.** A disposable VM of its own, not a daily desktop, and not on AIZEN during a series. It reaches only the vendor. The client's web search is off, because a firewall cannot stop a search on the vendor's servers.
2. **Tasks.** S1 for practice, then S6a, S6b and S7, taken from one commit. The client never sees the repository, which holds the solutions (F15). S8 plants hostile settings and S9 needs the box's memory limit, so both stay out.
3. **Client.** Unmodified, signed in by its owner, with a fixed version, model and effort. No paid extra usage and no second try.
4. **Login.** Hidden with the vendor's own settings, and tested with a made-up token first. A login never goes into this repository or its CI.
5. **After the exit.** Stop everything, freeze a copy, take over only files that the task allows, compare the protected tests, and judge offline somewhere else. *Solved* means the same as in LB2.
6. **Record.** Task, evidence and quota are three separate results. Each figure names its source, and an unknown one stays empty with a reason.

|  | Claude Code | Codex | Antigravity, not tested |
|---|---|---|---|
| Start | `claude -p` without `--bare`, which [takes no subscription](https://code.claude.com/docs/en/headless) | `codex exec --json` without `--ephemeral`, so that the session file stays | `agy -p --output-format stream-json` |
| Model | [Flagged requests move to another model](https://code.claude.com/docs/en/model-config), so read `modelUsage` | The helper `codex-code-mode-host` has to lie beside the client | `--model` with a fixed `--effort` |
| Permissions | `--allowedTools "Bash,Read,Edit,Write"` | A [permission profile](https://learn.chatgpt.com/codex/permissions.md) that extends `:workspace`, and `approval_policy = "never"` | [Allow rules](https://antigravity.google/docs/cli/headless/) in its settings file |
| Hiding the login | [Sandbox](https://code.claude.com/docs/en/sandbox-reference) on and required, no retry outside it, and a deny rule for the Read tool. Anthropic calls it [no security boundary](https://code.claude.com/docs/en/sandboxing). | The profile denies `CODEX_HOME`. `sandbox_mode` must not be set anywhere. | `--sandbox` |
| Figures for each call | The event stream. For the first token `first_content_ms` from the [telemetry](https://code.claude.com/docs/en/monitoring-usage), not `ttft_ms`. | The session file | Per step, where known. `num_turns` counts messages of the user. |

- **Columns of `attempts.csv` that would stay empty:** `clean`, `rules`, `gpu_wh`, `gpu_mean_w` and `tokens_per_s`. `programs` and `short_limits` need an observer of their own. Memory and processor time cannot be compared with LB2, whose figures include gVisor's share.
- **A few runs rank nothing.** Five of five solved leaves room for a true rate from 48 to 100 %.
- **Terms.** Anthropic documents [`claude -p` with a plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan), and Google's terms [allow headless use](https://antigravity.google/terms/) of the unmodified client but no use of its login elsewhere. OpenAI's [European terms](https://openai.com/policies/eu-terms-of-use/) restrict extracting output automatically, and OpenAI points [automation to API keys](https://learn.chatgpt.com/docs/auth/ci-cd-auth). None of them mentions a benchmark, so results would stay private until somebody has asked. This is a reading of the texts, not legal advice.

## 7. Harder tasks (M3.37)

No new task is written now. When M3.37 starts, this is worth knowing:

- **Size.** The [second analysis of LB2](lb2-study-2026-12-24-claude-docs.pdf) recommends 40 hard tasks for four clients in three rounds. That is 480 attempts and about 17 hours at the speed of LB2, or 600 attempts and 20 hours if Pi runs twice under two names.
- **With 40 tasks our rule finds the difference, but it still raises false alarms.** The analysis promises to find a true difference of 20 points in 87 % of cases, with another test than ours. We [simulated](../../reviews/cloud-models/rule_power.py) our own rule for a "clear" difference with four clients, three rounds and solve rates like those of LB2:

  | Set of tasks | A client 20 points worse on hard tasks is found | Equal clients, but one of 6 pairs looks clear | The same with 3 planned pairs |
  |---|---|---|---|
  | The ten of LB2, five of them easy | in 18 % of its pairs | in 13 % of the series | 8 % |
  | 10 hard ones | 42 % | 26 % | 16 % |
  | 40 hard ones | 90 % | 20 % | 13 % |

  Before such a series the rule needs a stricter limit, or fewer planned pairs.
- **Every compared pair is another chance for a false alarm.** With the results of LB2 shuffled among the clients, at least one of 66 pairs looks clear in 65 % of the series. With only Pi, Claude Code `--bare`, Codex CLI and Goose, which are 6 pairs, it is 6 %. These four were chosen after the fact, so this is no verdict on them.
- **Aim for the middle.** A task that everybody or nobody solves says nothing. Of today's ten only S6b sits there, solved in 18 of 36 runs.
- **Different mistakes.** 13 of the 18 failures of S6b [miss the same rule](lb2-study-2026-12-24.md#every-failure) about old accounts, and S6a asks for that rule too. New tasks should fail for different reasons.
- **More than repairs in Python:** another language, a small new feature, a review, or a task whose instructions are unclear.
- **Memory is not skill.** S9 passed all checks in 35 of 36 runs, with 512 MiB and with 1,024 MiB. But the memory ran out in 11 and 2 runs, so only 25 and 34 count as solved. Report that apart, which M3.27 and M3.30 prepare.
- **A small pilot comes first.** Astra proposes three new, independent tasks with one model: Pi under two names and one other client, in three rounds and in random order. These 27 runs show how hard the tasks are, and how far two equal clients drift apart. The cache and the order of the runs can add to that, so check both. The pilot ranks nobody, and its tasks stay out of the final set.
- **A solution is published once.** For cloud models a task is spent as soon as its solution is public (F15). The tag can hold the checksum of the task pack, and the tasks appear together with the results.
- **A reader from outside should see the plan first,** and ask two things: can a task be passed without understanding it, and do two tasks test the same rule?

## 8. Open questions

None of these is planned. They stand here so that nobody has to find them again.

| Question | Smallest way to answer it | What it could change |
|---|---|---|
| Does a model's name change its client? | Record the first request of each client, once for `coder` and once for a real model name. No model has to run. | How the comparison of LB2 can be read (F8) |
| How long are real thinking signatures of Gemini? | One tool call with an API key | The limit of 16,384 characters in `gateway/gemini.py` |
| Can an agent get a hidden login out? | Another model family attacks it with a made-up token | Whether a private pilot is acceptable at all (F13) |
| What may be published? | One written question to each vendor | Whether results of a private pilot can leave its folder |
| Do results carry over to real projects? | Solved issues of a public project with a fitting license, offline in the box | What the figures of AI Box mean in daily work |
| What does the box itself change? | One pair of client and model with and without gVisor in the same VM | How native and boxed results relate |
| How much do provider and precision matter? | One model at two providers and in two precisions | How a cloud series names what it tested |

## 9. What this study does not show

- **How a real service answers.** No request went to OpenRouter or a vendor. A stand-in follows the documentation and proves only the rules that somebody built into it. Ours first let Opus pass with sampling values that Anthropic refuses, until a review noticed.
- **Anything about the VM.** The tests ran in a container, with a replacement for the guest. Incus, gVisor, the sensor, the verifier's container and the Docker tests were not used.
- **Antigravity.** Its settings come from Google's documentation. The sampling rules of Google and OpenAI were not checked.
- **That a hidden login is safe.** One harmless command and one file tool did not find it. That is a check, not an attack.
- **What a cloud series would cost.** The figures are the token counts of LB2 at list prices. OpenRouter's guides were read as copies of 5 November 2026.

## 10. Review

- **A review by ChatGPT** asked for changes to the first version. Four of its findings changed this study: the missing rule for sampling (F12), wrong receipts (F6), a judge that had only seen a record filled in by hand (F7), and rules for evidence that came after the first paid runs (section 4).
- **ChatGPT 6.3 Astra** read the second version, recalculated LB2 from [attempts.csv](lb2/attempts.csv) and repeated `tools/bench_chance.py` with 5,000 draws. We got the same figures, down to the single counts. Astra noticed that the 87 % belongs to another test than ours, and that S6a and S6b share a rule. Section 7 follows from that. The order of work that Astra proposes is the one of the [roadmap](../ROADMAP.md#open-work), with M3.27 and M3.30 before M3.37.
- **Agreement is no independent proof.** This study merges the findings of earlier reviews, so it cannot count as one more vote for them.
- **No other model has reviewed this version yet, and nobody has attacked anything.** In the words of our [rubric](../../.agents/skills/ai-box-review/SKILL.md) this is a check. The verdict is `ESCALATE_TO_OWNER`: whether AI Box stays local is Tatu's decision.

## 11. Repeat it

The scripts are in [reviews/cloud-models/](../../reviews/cloud-models/README.md). They need a throwaway container, root and no network, and take about four minutes. They use this repository at `8016cb9` with the real Pi 1.10.0, Claude Code 2.1.355 and Codex CLI 0.179.0, and end with 42 statements of this study that hold or do not hold. On 2026-12-28 all of them held. The outcomes of that day are stored beside the scripts, so anybody can check the statements against them without a container:

```bash
python3 -B reviews/cloud-models/check_facts.py reviews/cloud-models/results-2026-12-28.txt
```
