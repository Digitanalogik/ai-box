# ADR-0004 — Require Qwen Code and Cline CLI in the tagged benchmark

- **Date** 2026-12-19
- **Status** Accepted by Tatu. Amends the client list in [ADR-0003](0003-reopen-stage1-benchmark.md), decision 1. The rest of ADR-0003 stands. [ADR-0008](0008-claude-code-messages-route.md) ended the deferral of Claude Code in decision 4, and that work is done.

## Context

ADR-0003 left Qwen Code and Cline CLI as candidates to evaluate. A [screening of CLI agents](../results/cli-screening-2026-12-19.md) found that both are Apache-2.0, run one task without an editor and document an OpenAI-compatible endpoint. They should fit the existing Chat Completions route. Neither has run in the sandbox yet.

## Decision

1. The first tagged benchmark must cover **Qwen Code** and **Cline CLI**, at the owner's request. With Pi, Hermes, OpenCode, DeepSeek Harness, Goose and Mistral Vibe, the planned roster has eight Chat clients.
2. Both pass the same gates as the other clients: a pinned offline image, a scripted S1, independent review, then a live S1 with reconciled usage. Isolation, telemetry, DLP and budgets stay unchanged.
3. `benchmark-v1.0.0` waits for a recorded S1 admission result from both. If one cannot qualify, record the blocker. Only Tatu can then release the tag without it.
4. Gemini CLI, Antigravity CLI, Copilot CLI, Freebuff, Aider and OpenHands CLI stay out of this round. Codex CLI stays on the Responses track. Claude Code stays deferred.

## Consequences

Eight clients need 320 tasks in the [balanced schedule](../harness-benchmark.md#balanced-run-order), compared with 180 for six. The work is tracked as M3.14 and M3.15 in the [M3 queue](../ROADMAP.md#56-tagged-harness-benchmark).
