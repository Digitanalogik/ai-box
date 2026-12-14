# Active Sprint Board — Milestone M1 (Working Workstation Sandbox)

**Owner / AI Lead:** Tatu (`master`) · **Operating Rules:** [AGENTS.md](../AGENTS.md) · **Playbook:** [TEAM.md](TEAM.md)

**Operating Topology (2× Gemini + Astra + Qwen):**
- **Gemini #1 (`agy` on `master`):** Principal Architect, Sprint Coordinator & Cross-Model Reviewer (reviews Astra & Qwen slices; keeps roadmap & integration clean).
- **Gemini #2 (`agy` in feature worktree):** Dedicated Feature Implementer (cross-reviewed by Astra).
- **ChatGPT 6.3 Astra (Codex):** Systems/Security Implementer & Adversarial Reviewer.
- **Qwen4-35B-A3B (VSCode / Cline):** Scoped Feature & Tooling Developer.
- **Claude Opus 5.5 (Claude Code):** Planned for Wave 2B (`m1-orchestrator`) or Wave 3 (`M2` Incus KVM `runsc` spike) once quota resumes.

---

## Wave 1 — Parallel Core Build (COMPLETED on `master`)

| Slice | Task Card | Merged Commit | Author | Adversarial Reviewer | Flaws Closed | Status |
|---|---|---|---|---|---|---|
| **M1.1** | [M1.1-gateway.md](tasks/M1.1-gateway.md) | `a7a9dc6` | **Gemini 4 Neon** | **ChatGPT 6.3 Astra** | **F04, F05** | `DONE` |
| **M1.2** | [M1.2-observe.md](tasks/M1.2-observe.md) | `efdf0ad` | **ChatGPT 6.3 Astra** | **Gemini 4 Neon** | **F06, F07, F08 (collector), F11** | `DONE` |
| **M1.3** | [M1.3-export.md](tasks/M1.3-export.md) | `55e9caa` | **Qwen4-35B-A3B** | **Gemini 4 Neon** | **F09 (export)** | `DONE` |

---

## Wave 2A — 3 Parallel Disjoint Slices (START IMMEDIATELY)

All three slices branch from current green `master` and have **zero overlapping write paths**. Every slice enforces `Author != Reviewer`:

| Slice | Task Card | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Flaws / Goals Closed | Status |
|---|---|---|---|---|---|---|---|
| **M1.4a** | [M1.4a-egress-mock.md](tasks/M1.4a-egress-mock.md) | `m1-egress-mock` (`feat/m1-egress-mock`) | **Qwen4-35B-A3B** *(VSCode / Cline)* | **Gemini #1** *(Antigravity on `master`)* | `egress/`, `mockllm/`, `tests/test_egress_proxy.py`, `tests/test_mock_llm.py` | **F10** + scripted Mock LLM (`M1.5`/`M3.2`) | `READY` |
| **M1.4b** | [M1.4b-attest-profiles.md](tasks/M1.4b-attest-profiles.md) | `m1-attest-profiles` (`feat/m1-attest-profiles`) | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini #1** *(Antigravity on `master`)* | `orchestrator/__init__.py`, `orchestrator/attest.py`, `policy/profiles/`, `tests/test_orchestrator_attest.py`, `tests/test_policy_profiles.py` | **F09 (attestation)** + multi-profile policy compiler | `READY` |
| **M1.4c** | [M1.4c-images-harness.md](tasks/M1.4c-images-harness.md) | `m1-images-harness` (`feat/m1-images-harness`) | **Gemini #2** *(Antigravity worker)* | **ChatGPT 6.3 Astra** *(Codex)* | `images/sandbox-base/`, `images/verifier/`, `tests/test_reference_harness.py` | Non-root agent base image, unarmed reference harness, independent verifier image | `READY` |

## Wave 2B — Final M1 Integration & Live Ubuntu Docker Exit Gate (After Wave 2A Merges)

| Slice | Task Card | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Flaws / Goals Closed | Status |
|---|---|---|---|---|---|---|---|
| **M1.4d + M1.5** | [M1.4-orchestrator.md](tasks/M1.4-orchestrator.md) | `m1-orchestrator` (`feat/m1-orchestrator`) | **Claude Opus 5.5** *(or Gemini #2)* | **ChatGPT 6.3 Astra** *(Codex)* | `orchestrator/docker_driver.py`, `orchestrator/cli.py`, `tests/test_orchestrator_driver.py`, `tests/test_e2e_docker.py`, `Makefile` (`test-docker` target) | **F09 (workstation Docker)** + Stage 1 5-scenario unarmed E2E gate | `BLOCKED_ON_WAVE_2A` |

---

## Owner Commands to Launch Wave 2A

```bash
# Run from the main repo root on green master:
python3 -B tools/wt.py create m1-egress-mock
python3 -B tools/wt.py create m1-attest-profiles
python3 -B tools/wt.py create m1-images-harness
python3 -B tools/wt.py list
```

### Copy-Paste Launch Prompt Pattern

Open each developer directly inside its assigned sibling worktree folder and pass:

> Read `AGENTS.md`, `SECURITY.md`, and `docs/tasks/<CARD>.md`. Verify your worktree and branch, implement the slice cleanly within your owned paths only, pass `make check` (and `-W error::ResourceWarning` on your tests), commit with your milestone prefix, and deliver the handoff report defined in `.agents/skills/slice-handoff/SKILL.md`. Stop for cross-model review.
