# Decisions

What Tatu decided, and why. Each page has 40 lines at most and is not rewritten: a newer decision replaces an older one and says so.

| ADR | Decision | Today |
|---|---|---|
| [0001](0001-runtime-d1-decision.md) | Use gVisor with its syscall sensor, inside a VM | In force |
| [0002](0002-adopt-nothing-new-lock-stack.md) | Adopt no other product. Freeze Stage 2. | In force, except for the end of development |
| [0003](0003-reopen-stage1-benchmark.md) | Continue with a tagged benchmark of coding agents | Carried out as LB1. Development stays open. |
| [0004](0004-require-qwen-code-and-cline.md) | Qwen Code and Cline have to be in it | Carried out |
| [0005](0005-common-chat-output-limit.md) | 32,000 output tokens for each call, for all Chat clients | Replaced by 0012 |
| [0006](0006-cold-cache-series.md) | Empty the prompt cache before every task | In force |
| [0007](0007-models-and-reasoning-levels.md) | Two models, every thinking level, one set of limits | In force, with the models of 0013 |
| [0008](0008-claude-code-messages-route.md) | Measure Claude Code over the Messages API, reported separately | Carried out |
| [0009](0009-configurable-memory-limit.md) | The memory limit is a setting, the same for all clients | In force |
| [0010](0010-antigravity-gemini-route.md) | Open the Gemini route and Antigravity (`agy`) as a benchmark subject | In force |
| 0011 | Grok Build and shared limits | On its own branch, not merged |
| [0012](0012-lb2-hard-tasks-and-cache-per-client.md) | LB2: hard tasks, one model, and the cache emptied once per client | Accepted with `benchmark-v2.0.0`. The sampling is in 0013, the limits of new series in 0015. |
| [0013](0013-sampling-per-model.md) | Every model runs with its own levels and its own sampling | In force |
| [0014](0014-keep-what-the-agent-wrote.md) | A series keeps the agent's work, every wrong value and the client's exit code | In force |
| [0015](0015-whole-window-for-pi.md) | Pi may use its whole window for one reply, and a task gets six hours | In force |
| [0016](0016-local-only.md) | For now, AI Box is for local use only: no cloud platform, no native client | In force |

A new decision gets the next number. It names what was decided, why, and what follows from it.
