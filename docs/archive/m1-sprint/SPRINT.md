# Historical Sprint Archive (Waves 1–2B & Pre-Reset Audit Cycle)

> **Single Active Tracker (`AGENTS.md` §4 #6):** Effective post-audit Reality-Reset, **[docs/ROADMAP.md](../../ROADMAP.md)** (Section 5: `P0` → `P1` → `P2` → `P3 / PARKED`) and `git log` are the sole active work trackers. This file is preserved as a **frozen historical sprint log** and is no longer updated on routine `GO!` merges.

**Owner / AI Lead:** Tatu (`master`) · **Operating Rules:** [AGENTS.md](../../../AGENTS.md) · **Playbook:** [TEAM.md](../../TEAM.md) · **Active Backlog:** [ROADMAP.md](../../ROADMAP.md)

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

## Wave 2B & Parallel Tracks — COMPLETED (`master` @ `7036c90`)

**Milestone M1 (`M1.1`–`M1.5`), M3 (`M3.1`–`M3.2`), and M4 (`M4.1`–`M4.2`) are all merged and green on `master` (`7036c90`)!**

| Slice | Task Card / Scope | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Flaws / Goals Closed | Status |
|---|---|---|---|---|---|---|---|
| **M3.2** | [harness-benchmark.md](../../harness-benchmark.md) (`benchmark/`) | Merged `38033ad` | **Qwen4-35B-A3B** | **Gemini #1** | `benchmark/` (`__init__.py`, `fixtures.py`, `scorecard.py`), `tests/test_benchmark.py` | 4-scenario unarmed fixtures (S1–S4) + JSON/HTML Trust & Cost Scorecard | `DONE` |
| **M4.1** | [k8s-deployment.md](../../k8s-deployment.md) (`M4.1`) | Merged `49352b1` | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini #1** | `gateway/auth_sidecar.py`, `gateway/token_review.py`, `gateway/postgres_store.py`, `tests/test_auth_sidecar.py`, `tests/test_token_review.py`, `tests/test_postgres_store.py` | **F12 (#1, #3)** — UID-isolated JWT sidecar, `TokenReview`, `PostgresStore` | `DONE` |
| **M3.1** | [harness-benchmark.md](../../harness-benchmark.md) (`images/harnesses/`) | Merged `5f53e30` | **Qwen4-35B-A3B** | **Gemini #1** | `images/harnesses/`, `tests/test_harness_wrappers.py` | Non-root harness wrappers (`aimo`, `hermes`, `pi`, `codex`), `registry.py`, hardened `launcher.py` | `DONE` |
| **M4.2** | [k8s-deployment.md](../../k8s-deployment.md) (`M4.2`) | Merged `55e0805` | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini #1** | `k8s/`, `tests/test_k8s_manifests.py` | **F12 (#1–#4)** — Hardened K8s, Cilium, gVisor `seccheck` & 49-key OTel manifests | `DONE` |
| **M1.4d + M1.5** | [M1.4-orchestrator.md](tasks/M1.4-orchestrator.md) | Merged `7036c90` | **Gemini #2** | **ChatGPT 6.3 Astra** *(2 rounds; Lead sign-off)* | `orchestrator/{attest,cli,docker_driver}.py`, `tests/test_{e2e_docker,orchestrator_attest,orchestrator_driver}.py`, `Makefile` (`test-docker`) | **F09 (workstation Docker)** + Stage 1 6/6 live Docker unarmed E2E gate | `DONE` |

---

## Active Pre-Wave-3 Slices (`master` @ `f23b539`)

| Slice | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Goal | Status |
|---|---|---|---|---|---|---|
| **Ops · Tier-1 `<5 s`** | Merged `baa5fb3` | **Qwen4-35B-A3B** | **Gemini #1** | `tests/test_reference_harness.py`, `tests/test_gateway_adversarial.py`, `tests/test_observe_wal.py`, `tests/test_harness_wrappers.py` | Restored `make check` `<5 s` (`AGENTS.md` §4 #3) with zero weakened security assertions | `DONE` |
| **M4.3 Prep · Stage 2 Gateway** | Merged `d09a84b` | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini #1** *(2 rounds)* | `gateway/stage2.py`, `tests/test_stage2_gateway.py` | Stage 2 HTTPS Gateway Adapter (pinned corporate-CA upstream TLS, per-peer/deadline DoS bounds, `PostgresStore`, `TokenReview`, `/readyz`, fail-closed outage audit) for `k8s/30-gateway.yaml` | `DONE` |
| **Audit · External Handover Pack** | Merged `642d8d7` | **Qwen4-35B-A3B** | **Gemini #1** *(2 rounds)* | `docs/audit/` (`README.md`, `HANDOVER.md`, `STATUS-MAP.md`, `BLIND-SPOTS.md`, `SESSION-AGENDAS.md`, `tools/refresh_evidence.sh`) | Honest-state ledger, 20-item blind-spot register, Finnish-legacy glossary & session agendas for external architect | `DONE` |
| **Audit · Adversarial Grill Brief** | Merged `8f6ac2a` | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini #1** | `docs/audit/ADVERSARIAL-BRIEF.md` | Independent 148-ref attacker-mindset assurance challenges, unproven production bets, 15 grill questions & 8 corporate promotion veto gates | `DONE` |
| **M3 · Live Benchmark Runner** | Merged `8a7df3b` | **Gemini #2** | **ChatGPT 6.3 Astra** *(Codex, 2 rounds)* | `benchmark/runner.py`, `tests/test_benchmark_runner.py` | End-to-end Stage 1 multi-scenario CLI wiring `fixtures` + `DockerOrchestrator` + `registry` + `scorecard` (D22 counter, BR-01..BR-12 addressed) | `DONE` |
| **Audit · Red-Team Perspective** | Merged `32b81ad` | **Qwen4-35B-A3B** *(uncensored)* | **Astra + Gemini #1** *(Lead `GO!`)* | `docs/audit/REDTEAM-PERSPECTIVE-QWEN.md` | Unfiltered red-team lead list (RT-01..RT-20; raw leads to verify against code during flagship audit) | `DONE` |
| **Audit · Gemini Perspective** | Merged `bd66307` | **Gemini #2** | **Gemini #1** *(317/317 refs verified)* | `docs/audit/PERSPECTIVE-GEMINI.md` | Cross-subsystem seam analysis, 5 unmodeled threat classes, 7 highest-regret bets & unknown-unknowns discovery playbook | `DONE` |
| **Audit · Flagship Review (Fable 5.2)** | Merged `883e34a` | **Claude Fable 5.2** | **Gemini #1** *(31/31 refs verified)* | `docs/audit/EXTERNAL-AUDIT-FABLE.md` | Cold 50/50 security audit (FBL-01..FBL-10 incl. proven `id()` ring bug), retrospective, Return-to-Reality orders & live VM rehearsal runbook | `DONE` |
| **Audit · Flagship Review (Carbon)** | Merged `f23b539` | **Gemini 4 Carbon** | **Gemini #1** *(138/138 full-path refs verified)* | `docs/audit/EXTERNAL-AUDIT-CARBON.md` | Parallel cold 50/50 flagship security audit (`CBN-01`..`CBN-14`, proven multi-part DLP bypass & Incus ACL gap), retrospective, Return-to-Reality orders, VM runbook & ecosystem reference | `DONE` |

**Wave 3 Trigger (Owner):** Provision Incus KVM lab VM (`sudo apt install -y incus incus-client qemu-system-x86`, `incus admin init --minimal`, `bash tools/incus_lab.sh create`) to unlock **M2.1–M2.3** (`runsc` + `seccheck`) and **M4.3** (`k3s` + `Cilium`).
