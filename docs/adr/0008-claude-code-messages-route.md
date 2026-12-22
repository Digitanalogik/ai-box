# ADR-0008 — Open the Messages route and Claude Code as a benchmark subject

- **Date** 2026-12-22
- **Status** Accepted by Tatu and carried out on 2026-12-22 ([study](../results/claude-code-study-2026-12-22.md)). Ends the deferral of Claude Code and its Messages relay in [ADR-0003](0003-reopen-stage1-benchmark.md), decision 1, and [ADR-0004](0004-require-qwen-code-and-cline.md), decision 4. The rest of both stands.

## Context

LB1 compared eight Chat clients. Codex CLI followed on the Responses API. Claude Code uses a third API, Messages. Before this decision the gateway supported it only in part and the lab route refused it. Earlier decisions had kept Claude Code out of the first round. Tatu wants it in the benchmark, for research, security, observability and learning.

## Decision

1. Build M3.8 (Messages route) and M3.9 (Claude Code).
2. Claude Code runs only in the existing sandbox: a disposable VM without network, gVisor, the gateway and the local models. No Anthropic account, key or cloud route is used.
3. We work from public documentation and from the requests that our own endpoint receives. We do not modify the program or reverse engineer it.
4. Anthropic [does not support](https://code.claude.com/docs/en/llm-gateway) routing Claude Code to non-Claude models. That is acceptable here. Results count as client compatibility evidence. They are opt-in, reported by protocol and never mixed with LB1.
5. If an older design decision blocks Claude Code, change that decision. The study records every such change, before and after. I1–I10 stay in force.
6. If a documented switch in Claude Code removes something that the gateway refuses, use the switch. The gateway accepts a new field only when recorded requests show that the pinned version needs it.
7. Support bare and normal mode, starting with bare. Each mode is a benchmark subject of its own on the same image, `claude-bare` and `claude-normal`. One series can compare them, switching needs no redesign, and every result names its mode.
8. Every client keeps the same limits. The memory limit becomes a setting ([ADR-0009](0009-configurable-memory-limit.md)).

## Consequences

AI Box speaks three protocols, and both modes are measured. The [study](../results/claude-code-study-2026-12-22.md) has the results, every changed design decision before and after, and the post-mortem. The [design study](../results/claude-code-design-2026-12-22.md) keeps the plan as it was written.
