# Documentation Routing Map (For AI Agents & Humans)

> **AI Agent Rule (`AGENTS.md`):** Read **only** the `ACTIVE` documents needed for your assigned slice. Do **not** waste context window scanning `FROZEN` or `ARCHIVE` files unless Tatu explicitly instructs you to.

---

## 1. `ACTIVE` — Current Source of Truth (`PoC v1`: Isolated Incus VM Live Proof)

| File | Audience | Purpose |
|---|---|---|
| **[ROADMAP.md](ROADMAP.md)** | Agents & Lead | **Sole active work tracker.** Section 5 (`P0` → `M2` → `P1` → `P2` → `P3/PARKED`) governs all upcoming work; Section 3 feeds `make backlog`. |
| **[QUICKSTART-LIVE.md](QUICKSTART-LIVE.md)** | Operator (Finnish) | Direct terminal commands & known traps for local Docker, local LLM, and LAN-isolated Incus KVM VM runs. |
| **[ESITTELY-FI.md](ESITTELY-FI.md)** | Humans (Finnish) | Up-to-date Finnish executive & architectural overview of the system (`master @ 55d3ced`). Agents working on code slices do not need to read this. |
| **[results/vm-rehearsal-2026-12-15.md](results/vm-rehearsal-2026-12-15.md)** | Agents & Lead | First live dark Incus KVM VM rehearsal log (`P0.1` 7/7 ACL PASS, `make test-docker` 6/6, `S1`–`S4` reference scorecard, observed VM findings). |
| **[architecture.md](architecture.md)** | Agents & Humans | Core 6-subsystem architecture, 3-schema audit pipeline (`D56`), Evidence Barrier, and typed `HOLD` recovery. |
| **[harness-benchmark.md](harness-benchmark.md)** | Agents & Humans | Pluggable harness contract (`Pi`, `Hermes`, `AIMO`, `Codex`), unarmed scenarios `S1–S4`, Independent Verifier, and Trust & Cost Scorecard. |
| **[testing.md](testing.md)** | Agents & Lead | 3-Tier testing model (`make check`, `make test-docker`, `tools/incus_lab.sh`) and the `M2` 48-hour empirical `D1` spike checklist. *(Note: Use rootful `DOCKER_HOST=unix:///var/run/docker.sock` inside the isolated Incus KVM VM; host rootless Docker is unsupported in PoC v1.)* |

---

## 2. `REFERENCE` — Team Playbook & Flagship Audits (Read Only When Relevant)

| File | Purpose |
|---|---|
| **[TEAM.md](TEAM.md)** | Multi-agent operating model (`tools/wt.py`, cross-model review, Reality-Reset guardrails). |
| **[TIETOTURVA-YHTEENVETO-FI.md](TIETOTURVA-YHTEENVETO-FI.md)** | Finnish executive security & 7-audit synthesis (`I10` proof table, closed `F01–F11`/`P0`, open `P1`, Stage-2 veto gates). *(Humans only; agents skip.)* |
| **[AI-JOHTAMINEN-FI.md](AI-JOHTAMINEN-FI.md)** | Finnish AI-leadership case study & Reality-Reset retrospective (1 human Lead + 4 specialized models). *(Humans only; agents skip.)* |
| **[visual-prompts.md](visual-prompts.md)** | Master prompts for the 3 architecture diagrams under `docs/images/`. |
| **[audit/EXTERNAL-AUDIT-CARBON.md](audit/EXTERNAL-AUDIT-CARBON.md)** | Flagship external security audit & live-rehearsal operator manual (source for `P0`/`P1` items and `CBN-*` reproducers). |
| **[audit/EXTERNAL-AUDIT-FABLE.md](audit/EXTERNAL-AUDIT-FABLE.md)** | Parallel flagship external security audit & Return-to-Reality orders (source for `FBL-*` findings). |

---

## 3. `FROZEN — FUTURE VISION` (Do NOT Edit or Review Until Stage-2 Unlock)

- **[k8s-deployment.md](k8s-deployment.md)** — Stage 2 Enterprise Kubernetes (`k8s/`, Cilium, Postgres, Auth Sidecar, OTel). **Frozen per `AGENTS.md` §4 #1** until `PoC v1` completes `>= 10` real live VM runs and a target cluster exists.

---

## 4. `ARCHIVE` — Frozen Phase-0 Baseline & Historical Logs (SKIP by Default)

> **Guardrail:** `backlog.md`, `decisions.md`, `validation.md`, and `results/*.json` are machine-checked by `tests/test_traceability.py`. Keep them intact at their current paths, do **not** edit them during routine slices, and skip reading them unless tracing a legacy `D1–D56` ID.

- **Phase-0 Finnish Baseline (`D1–D56` traceability anchors):** `decisions.md`, `backlog.md`, `validation.md`, `operations.md`, `verification.md`, `synthesis.md`, `lab-results.md`, `integration.md`, `results/*.json`.
- **Pre-Audit Supporting Briefs:** `audit/README.md`, `audit/HANDOVER.md`, `audit/STATUS-MAP.md`, `audit/BLIND-SPOTS.md`, `audit/ADVERSARIAL-BRIEF.md`, `audit/PERSPECTIVE-GEMINI.md`, `audit/REDTEAM-PERSPECTIVE-QWEN.md`, `audit/SESSION-AGENDAS.md`.
- **Closed Sprint & Wave History:** `SPRINT.md`, `tasks/M1.*.md`, `parallel.md`, `parallel/*.md`, `next.md`.
