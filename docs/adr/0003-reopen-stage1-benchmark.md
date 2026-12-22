# ADR-0003 — Reopen Stage 1 for a tagged harness benchmark

- **Date** 2026-12-18
- **Status** Accepted by Tatu. Supersedes the development freeze, owner-only test scope and archive plan in [ADR-0002](0002-adopt-nothing-new-lock-stack.md). Client list amended by [ADR-0004](0004-require-qwen-code-and-cline.md). [ADR-0008](0008-claude-code-messages-route.md) ended the deferral of Claude Code in decision 1, and that work is done.

## Context

The [Pi and Hermes study](../results/harness-compare-2026-12-18.md) found equal output digests and different resource use on one small repair. We want to measure that difference across more harnesses and a larger task on the same local Qwen4 model.

## Decision

1. Reopen Stage 1 development. Start with headless OpenCode and DeepSeek Harness alongside Pi and Hermes. Evaluate Qwen Code and Cline CLI next. Keep Codex CLI on a separate Responses track. Tatu deferred Claude Code and its Messages relay beyond the first round. Include the gateway, relay, fixtures, tests and measurement work needed to run them.
2. Keep the existing VM, runtime and model stack as the baseline. Stage 2 stays frozen. Preserve I1–I10, independent review and owner release authority.
3. Publish a reviewed benchmark tag before the comparison. Record the roster before tagging and rerun every admitted client from that revision, including Pi and Hermes. Preserve the earlier study and distinguish preliminary runs from the tagged results.
4. Report native protocols separately. Record unsupported clients, failed tasks, missing evidence and resource limits. A benchmark tag grants no export approval or safety certification.

## Consequences

The [M3 work queue](../ROADMAP.md#56-tagged-harness-benchmark) defines the slices. The [experiment protocol](../harness-benchmark.md#tagged-comparison) defines comparability. Other PoC debt remains recorded. The P2.6 choice to keep the current infrastructure stands.
