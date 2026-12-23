# ADR-0010 — Open the Gemini route and Antigravity (`agy`) as a benchmark subject

- **Date** 2026-12-22
- **Status** Accepted by Tatu on 2026-12-22 ([design study](../results/antigravity-design-2026-12-22.md)).

## Context

AI Box runs ten coding agents over three APIs: Chat, Responses and Messages. Google Antigravity CLI (`agy`) is published as a standalone Linux binary whose only documented API-key and custom-endpoint path (`modelProvider: "gemini"`, `GEMINI_API_KEY`, `GOOGLE_GEMINI_BASE_URL`, `customModelsConfig`) speaks the Gemini Developer API. Local Radiance (2.5.0 at decision time; 2.11.0 during live testing) serves Chat, Responses and Messages, not Gemini.

## Decision

1. Add **Antigravity** as harness ID `antigravity` (binary `/usr/local/bin/agy`, image `agent-sandbox/harness-antigravity:dev`).
2. Run unmodified `agy` v1.6.2 strictly inside the existing Stage 1 sandbox: a disposable NIC-less Incus KVM guest, gVisor (`runsc`), `seccheck`, the hardened gateway and local Radiance models. No Google account, real provider key or cloud route is used.
3. Add a fourth gateway protocol (`gemini`) enforcing all invariants `I1`–`I10` directly on the wire payload `agy` emits, paired with a host-side Gemini-to-Chat translator in the host relay targeting local Radiance. Reconcile usage against Radiance's `/metrics` counters.
4. Keep existing `openai`, `responses` and `anthropic` gateway routes untouched ahead of M3.8: add only a minimal behavior-preserving dispatch hook in `gateway/server.py` (separate commit) and isolate new logic in `gateway/gemini.py` and `tools/gemini_bridge.py` (`<= 20` decision points per new function).
5. Install the pinned closed-source release `v1.6.2` (`cli_linux_x64.tar.gz`) offline from Google's official Linux manifest, verifying both the manifest SHA-512 and pinned SHA-256 digests of the archive and binary. Work strictly from public documentation and requests received by our own endpoint; never reverse engineer or modify the binary.
6. Report Antigravity results separately as host-bridged `gemini` protocol compatibility evidence, never mixed with LB1 or claimed as a measurement of Google's Gemini models. Keep common container limits unless live measurement requires a shared change ([ADR-0009](0009-configurable-memory-limit.md)).

## Consequences

AI Box speaks four protocols while preserving strict `I1`–`I10` boundaries and zero cloud credentials. Every live discovery, protocol detail, resource peak and control result is published in the companion field study.
