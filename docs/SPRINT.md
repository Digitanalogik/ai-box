# Active Sprint Board — Milestone M1 (Working Workstation Sandbox)

**Owner / AI Lead:** Tatu (`master`) · **Operating Rules:** [AGENTS.md](../AGENTS.md) · **Playbook:** [TEAM.md](TEAM.md)

**Operating Topology (2× Gemini + Astra + Qwen + Claude):**
- **Gemini #1 (`agy` on `master`):** Principal Architect, Sprint Coordinator & Cross-Model Reviewer.
- **Gemini #2 (`agy` in feature worktree):** Dedicated Feature Implementer (cross-reviewed by Astra).
- **ChatGPT 6.3 Astra (Codex):** Systems/Security Implementer & Adversarial Reviewer.
- **Qwen4-35B-A3B (VSCode / Cline):** Scoped Feature & Tooling Developer.
- **Claude Opus 5.5 (Claude Code):** Available for Wave 2B (`m1-orchestrator`) or Wave 3 (`M2` Incus KVM `runsc` spike) once quota resumes.

---

## Wave 1 — Parallel Core Build (COMPLETED on `master`)

| Slice | Task Card | Merged Commit | Author | Adversarial Reviewer | Flaws Closed | Status |
|---|---|---|---|---|---|---|
| **M1.1** | [M1.1-gateway.md](tasks/M1.1-gateway.md) | `a7a9dc6` | **Gemini 4 Neon** | **ChatGPT 6.3 Astra** | **F04, F05** | `DONE` |
| **M1.2** | [M1.2-observe.md](tasks/M1.2-observe.md) | `efdf0ad` | **ChatGPT 6.3 Astra** | **Gemini 4 Neon** | **F06, F07, F08 (collector), F11** | `DONE` |
| **M1.3** | [M1.3-export.md](tasks/M1.3-export.md) | `55e9caa` | **Qwen4-35B-A3B** | **Gemini 4 Neon** | **F09 (export)** | `DONE` |

---

## Wave 2A — Parallel Foundation Build (COMPLETED on `master`)

| Slice | Task Card | Merged Commit | Author | Adversarial Reviewer | Flaws / Goals Closed | Status |
|---|---|---|---|---|---|---|
| **M1.4a** | [M1.4a-egress-mock.md](tasks/M1.4a-egress-mock.md) | `b375f5c` | **Qwen4-35B-A3B** | **Gemini #1** | **F10** + scripted Mock LLM (`M1.5`/`M3.2`) | `DONE` |
| **M1.4b** | [M1.4b-attest-profiles.md](tasks/M1.4b-attest-profiles.md) | `3fb3994` | **ChatGPT 6.3 Astra** | **Gemini #1** | **F09 (attestation)** + multi-profile policy compiler | `DONE` |
| **M1.4c** | [M1.4c-images-harness.md](tasks/M1.4c-images-harness.md) | `32c11fc` | **Gemini #2** | **ChatGPT 6.3 Astra** | Non-root base image (`UID/GID 10001`), reference harness, independent verifier | `DONE` |

---

## Wave 2B — Final M1 Integration & Live Ubuntu Docker Exit Gate (**READY NEXT**)

All Wave 1 and Wave 2A dependencies are merged on `master` (`32c11fc`). Wave 2B wires every subsystem together and passes the live Stage 1 unarmed Docker exit gate:

| Slice | Task Card | Worktree / Branch | Suggested Author | Adversarial Reviewer | Owned Write Paths | Flaws / Goals Closed | Status |
|---|---|---|---|---|---|---|---|
| **M1.4d + M1.5** | [M1.4-orchestrator.md](tasks/M1.4-orchestrator.md) | `m1-orchestrator` (`feat/m1-orchestrator`) | **Gemini #2** *(or Claude Opus 5.5)* | **ChatGPT 6.3 Astra** *(Codex)* | `orchestrator/docker_driver.py`, `orchestrator/cli.py`, `tests/test_orchestrator_driver.py`, `tests/test_e2e_docker.py`, `Makefile` (`test-docker` target) | **F09 (workstation Docker)** + Stage 1 5-scenario unarmed E2E gate | `READY` |

*(Optional parallel prep while `m1-orchestrator` runs: **Qwen** can start **M3.2** synthetic 4-scenario unarmed benchmark fixture repos & scorecard scaffold in a disjoint `benchmark/` worktree once M1.4d begins.)*

---

## Owner Command to Launch Wave 2B Tomorrow

```bash
# Run from the main repo root on green master:
python3 -B tools/wt.py create m1-orchestrator
python3 -B tools/wt.py list
```

### Copy-Paste Launch Prompt (`m1-orchestrator`)

> Read `AGENTS.md`, `SECURITY.md`, and `docs/tasks/M1.4-orchestrator.md`. Verify your worktree (`feat/m1-orchestrator`) and branch, wire the merged Wave 1 + Wave 2A subsystems into `orchestrator/docker_driver.py`, `orchestrator/cli.py`, Tier-1 unit tests (`tests/test_orchestrator_driver.py`), and Tier-2 unarmed Docker E2E tests (`tests/test_e2e_docker.py` + `Makefile` `test-docker` target), pass `make check` (`<5 s`), commit with prefix `[M1 orchestrator]`, and deliver the `.agents/skills/slice-handoff/SKILL.md` report. Stop for cross-model review by Astra.
