# Studies and evidence

Each study says what was run, what came out and what it does not show. Studies are kept as they were written: a later finding goes into a new study or a marked correction. Commit names and branches in studies from before 2026-12-20 refer to [ai-box-dev](https://github.com/Digitanalogik/ai-box-dev).

For the short version, read [what we have learned](../LESSONS.md).

## If you read only three

1. [Claude Code in AI Box](claude-code-study-2026-12-22.md). The most complete one about a single client: results, failure controls, post-mortem and how to repeat it.
2. [Supervised live round](live-round-2026-12-18.md). What the box costs per call, what the sensor sees and what it misses, and what happens when something fails.
3. [LB2](lb2-study-2026-12-24.md). All clients on the same ten tasks: which one for what, every failure, and what we got wrong. Its predecessor [LB1](https://git.viest.in/lb1/) compared eight clients on small tasks, and its successor [LB3](lb3-study-2026-12-28.md) seven local models with one client.

## By question

| Question | Study |
|---|---|
| **Does the isolation hold, and what does it cost?** | |
| Can the VM reach the host or the home network? | [First VM rehearsal](vm-rehearsal-2026-12-15.md) |
| What do gVisor and its sensor cost? | [D1 experiment](d1-gvisor-spike-2026-12-16.md), decided in [ADR-0001](../adr/0001-runtime-d1-decision.md) |
| How long does the check before the key take? | [With runc](attest-latency-2026-12-17.md), [with gVisor](live-round-2026-12-18.md#attestation-latency-under-gvisor) |
| What does the box look like from inside, and what does the sensor miss? | [Supervised live round](live-round-2026-12-18.md) |
| Should we use existing products instead? | [Build or adopt](p26-build-vs-adopt-2026-12-18.md), decided in [ADR-0002](../adr/0002-adopt-nothing-new-lock-stack.md) |
| **Does a client work in the box?** | |
| Pi, the first client | [Study](pi-study-2026-12-16.md) and [run log](pi-live-2026-12-16.md) with a model in the VM, [study](p21-study.md) with the model on the host |
| Pi against Hermes | [Comparison](harness-compare-2026-12-18.md) |
| Which other clients come into question? | [Screening](cli-screening-2026-12-19.md) |
| OpenCode, Goose, DeepSeek Harness | Scripted runs: [OpenCode](oc-s1-04.md), [Goose](g-s1-05.md), [DeepSeek Harness](ds-s1-02.md) |
| Mistral Vibe | [Protocol study](vibe-design-2026-12-19.md) |
| Qwen Code | [First run with a memory failure](qc-s1-06.md), [corrected run](qc-s1-07.md) |
| Cline | [Protocol study](cline-design-2026-12-19.md), [scripted run](cl-s1-18.md) |
| Codex CLI over Responses | [Study](codex-responses-2026-12-21.md) |
| Claude Code over Messages | [Study](claude-code-study-2026-12-22.md), [design before the work](claude-code-design-2026-12-22.md) |
| Antigravity (`agy`) over Gemini | [Study](antigravity-study-2026-12-22.md), [design before the work](antigravity-design-2026-12-22.md) |
| **Can we trust the benchmark?** | |
| Do sampling and usage agree on every call? | [Live confirmation](l4-live-2026-12-18.md) |
| What ends a large task too early? | [Large-context check](ctx-131072-2026-12-19.md) |
| Does swapping the model empty the cache? | [Benchmark setup](lb-setup-2026-12-19.md) |
| Do all eight clients work live, with both models? | [Pilot](lb-pilot-2026-12-19.md), [smoke test](lb-smoke-2026-12-19.md) |
| **Which client and which model should I use?** | |
| Seven local models with the same agent, Pi (22 settings, 660 tasks) | **[LB3](lb3-study-2026-12-28.md)** with its [data](lb3/README.md), [interactive report](https://git.viest.in/lb3/), [plan written before the run](lb3-study-plan-2026-12-27.md), [service record](lb3-model-service-2026-12-27.json) and [pre-run model check](lb3-model-check-2026-12-28.json). Three Finnish PDF analyses of the same attempts: [AI Factory decision memo](../fi/LB3-AI-Factory.pdf), [Gemini 4 Carbon slide deck](../fi/AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) and [audit of Carbon's deck](../fi/AI-BOX-LB3-Carbon-Audit.pdf) |
| All twelve subjects on ten tasks: skill, time, tokens, memory, and every failure | **[LB2](lb2-study-2026-12-24.md)** with its [data](lb2/README.md), and the [plan written before the run](lb2-study-plan-2026-12-23.md). Two more analyses of the same attempts: [by Gemini](lb2-study-2026-12-24-gemini.md), and a [PDF with charts](lb2-study-2026-12-24-claude-docs.pdf) |
| **Could AI Box use cloud models?** | [A study kept for later](cloud-models-study-2026-12-28.md): OpenRouter, the vendors' own clients and subscriptions, tested against scripted stand-ins only. For now, AI Box is for local use only ([ADR-0016](../adr/0016-local-only.md)). The study also says where AI Box stands, and [what harder tasks need](cloud-models-study-2026-12-28.md#7-harder-tasks-m337) |
| **How healthy is the project itself?** | [Carbon’s gateway audit](audit-review-2026-12-27.md) ([in Finnish](../fi/AUDITOINTI-2026-12-27.md)) and [Astra’s check of LB2 evidence and LB3 readiness](audit-review-2026-12-27-astra.md) (in Finnish), both on 2026-12-27. Earlier [project review](project-review-2026-12-22.md), checked by Astra and by [Gemini](project-review-2026-12-22-gemini.md) |

## Files next to the studies

- `lb2/` and `lb3/` hold the figures of LB2 and LB3 as CSV. The attempts themselves are in [ai-box-results](https://github.com/Digitanalogik/ai-box-results/tree/main/campaigns) (`lb1-v1`, `lb2-v1`, `lb3-v1`). Here are only their checksums (`lb2/raw-files.txt`, `lb3/raw-files.txt`).
- `*-report.json` is the recomputed report of a series. The folder with the same prefix holds one file for each attempt: `agy-` Antigravity, `cc-` Claude Code, `cdx-` Codex, `lb-` the pilots before LB1.
- In these files `failed` can also mean a task that ran out of time or a result on hold ([M3.30](../ROADMAP.md#open-work)). `independent_tests_passed` says whether the tests passed.
- `*.sha256` lists checksums, and `make check` compares them all. By hand, use `sha256sum -c FILE` in this folder. If the paths in the file start with `docs/results/`, use it in the root of the repository instead.
- The files hold counts, sizes, times and digests, never a prompt or an answer. `cc-holds.json` also has the few characters that a rule matched.
- The scripts that made them are in [reviews/](../../reviews/README.md).
