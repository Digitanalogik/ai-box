# ADR-0002: Adopt nothing new; lock the stack and close PoC v1 as research and development

> **Partially superseded on 2026-12-18.** [ADR-0003](0003-reopen-stage1-benchmark.md) reopens Stage 1 for the harness benchmark. The infrastructure choice and Stage 2 freeze remain in effect.

- **Date:** 2026-12-18 · **Status:** Accepted (owner) · **Refs:** `P2.6`, `C5`, `C6`, `P2.7`, Stage 2 freeze
- **Evidence:** [P2.6 review](../results/p26-build-vs-adopt-2026-12-18.md), [harness comparison](../results/harness-compare-2026-12-18.md), [L4 live confirmation](../results/l4-live-2026-12-18.md) · reviewed by Astra (APPROVE, corrections AST-01 to AST-03 applied)

## Context

`P2.6` asked whether to replace commodity isolation and gateway layers with E2B, kubernetes-sigs/agent-sandbox, LiteLLM or similar tools. The review found the commodity layers already adopted (Incus KVM, Docker, gVisor with seccheck, Pi and Hermes, the local model server). What this repository builds is the trust logic between them. That logic costs about 35 ms per model call, and no candidate provides it. The prototype has served its purpose as a technology spike and proof of concept.

## Decision

1. **Adopt nothing new.** No candidate from the review replaces a layer now.
2. **Lock the stack as it is:** Incus 6.0.5 KVM with NIC-less run copies, Docker with gVisor `runsc release-20261207.4` and seccheck, Pi 1.10.0, Hermes Agent 0.19.0, and the Stage 1 gateway, export gate and scorecard at the integration of this decision.
3. **Close PoC v1 as completed research and development** and prepare the repository for archiving. Do not extend features; Stage 2 stays frozen.
4. **Allowed after this decision:** a few owner-run live tests on the locked stack to judge feasibility, using the existing runbook.

## Consequences

1. Open items stay recorded as unfinished, not scheduled. They include `C3` (key separation), `C5` (golden template lineage), `C6` (telemetry for verdicts), `C8`, `C9` (host listener) and `P2.2` to `P2.5` and `P2.7` (verifier independence).
2. `runtime_verified` and `release_gate_opened` remain false. No result here certifies a harness as safe to run unrestricted.
3. Revisit only on the triggers in the review: concurrent or team use, a Stage 2 cluster or sponsor, several model providers, or a sandbox product with attestation and telemetry hooks.
4. The locked versions age. Before reuse, check the pinned runsc, harness and Python dependencies against current advisories, as the LiteLLM supply-chain incidents of 2026 illustrate.
