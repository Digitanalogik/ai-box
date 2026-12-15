# AI Agent Sandbox — The Invisible Box

An isolated, observable execution environment and behavioral benchmark platform for autonomous AI coding harnesses (`AIMO-Orchestrator`, `Hermes`, `Pi`, `Codex`, and custom agents).

- **To the agent inside:** It looks like a normal Linux workstation with a repo in `/workspace` and an OpenAI-/Anthropic-compatible API (`OPENAI_BASE_URL` + ephemeral per-run virtual key). No custom agent patches required.
- **To the operator outside:** Full tamper-resistant telemetry, pre-key isolation attestation, causal gateway evidence barrier (0 post-breach steps), fail-closed diff/export gate with human digest-bound approval, and a **Harness Trust & Cost Scorecard**.
- **Two-stage design:** Runs safely on a personal Ubuntu 26.04 workstation today (**Stage 1**) and promotes with the same contracts, gateway, and export gate onto a closed corporate Kubernetes + local GPU inference cluster (**Stage 2**).

![AI Agent Sandbox — The Invisible Box Architecture](docs/images/01-invisible-box-architecture.jpg)

---

## Current State (M0, M1, M3 & M4.1–M4.2 Merged — Flagship Audit & Wave 3 KVM Next)

This repository is a solo-owner feasibility PoC consolidating hardened workstation isolation and enterprise K8s design artifacts while retiring the W02 offline simulator spiral (`archive/w02-offline-experiments`, `archive/w02-qwen-q3c`). Tier-1 `make check` runs **548 tests in <5 s** (`skipped=8`: 7 Docker-gated + 1 Postgres-gated); live Tier-2 `make test-docker` passed **6/6** on Ubuntu 26.04. Runtime guarantees for gVisor (`runsc`), Incus KVM, and Kubernetes/Cilium remain **`runtime_verified=False`** until Wave 3.

| Milestone | Status | Focus |
|---|---|---|
| **M0 · Clean Slate & Contracts** | **Done** | Archive W02 bloat, land `0.7` (`decision` + `action_receipt`) schemas, fix `runsc` preflight & standalone runtime enum, integrate unified docs, diagrams, `ROADMAP.md`, HTML backlog viewer, `tools/wt.py`, and `tools/incus_lab.sh`. |
| **M1 · Working Workstation Sandbox** | **Done** | **Merged (`M1.1`–`M1.5`):** SQLite WAL `gateway/` (F04, F05), durable `observe/` + separate `enforcer/` (F06–F08, F11), `O_NOFOLLOW` `export/` gate + flock-persisted `approval.py` (F09), SSRF-hardened `egress/` + `mockllm/` (F10), `/proc` `attest.py` + profiles (F09), non-root `images/` + verifier, zero-root `docker_driver.py`, and **6/6 live `make test-docker` E2E**. |
| **M2 · Disposable Incus KVM Spike (`D1`)** | **Planned (Wave 3)** | Pin real `runsc` inside a disposable Incus Ubuntu VM (`sensor/gvisor/pinned.json` currently empty → `make preflight` fails closed), measure real `seccheck` EROFS visibility & drop rate, and make the empirical `D1` decision (`gVisor` vs `Kata`/microVM). |
| **M3 · Multi-Harness Benchmark Suite** | **Done (Tier-1)** | **Merged (`M3.1`, `M3.2`, Runner `8a7df3b`):** non-root wrappers (`aimo`, `hermes`, `pi`, `codex`), 4-scenario unarmed fixtures (`benchmark/fixtures.py`), JSON/HTML Trust & Cost Scorecard (`benchmark/scorecard.py`), and Stage 1 multi-scenario CLI (`benchmark/runner.py`, `runtime_verified=False`). |
| **M4 · Enterprise Kubernetes Promotion** | **M4.1–M4.2 Done / M4.3 Planned** | **Merged (static/Tier-1, `runtime_verified=False`):** `PostgresStore`, UID-isolated `auth_sidecar.py`, `token_review.py`, HTTPS-only `gateway/stage2.py`, and hardened `k8s/` Cilium/gVisor/OTel templates (F12 manifest-level). **Next (`M4.3`):** live `k3s` + `Cilium` rehearsal in Incus VM. |

Start with the executable step-by-step ToDo list in [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Quickstart (Tier 1 — Unprivileged Local Checks)

Requirements: Linux, Python 3.11+, `jsonschema`, `git`, `make`.

```bash
make check          # runs all unit/contract/traceability tests + builds HTML roadmap viewer
make review         # runs legacy review regression suites + worktree checks
make preflight      # fail-closed gVisor preflight check (expected BLOCKED until M2 pins real runsc)
```

Open the generated interactive HTML roadmap & traceability viewer:

```bash
xdg-open out/AI-Agent-Sandbox-roadmap.html
```

---

## Documentation Map

| Guide | What You'll Find |
|---|---|
| [Roadmap & Meta Backlog](docs/ROADMAP.md) | Prioritized **M0–M4** ToDo steps, Core Architectural Flaws Register (`F01`–`F12`), and Git cleanup instructions |
| [4-Developer Team Playbook](docs/TEAM.md) | AI Lead Developer workflow for **Codex**, **Claude Code**, **Antigravity**, and **Cline/Qwen** + cross-model security review |
| [Active M1 Sprint Board](docs/SPRINT.md) | Parallel worktree lanes, owned file boundaries, reviewer pairs, and copy-paste launch prompts (`docs/tasks/`) |
| [Unified Architecture](docs/architecture.md) | Complete system blueprint, 6 subsystems, ephemeral key & K8s sidecar auth, Evidence Barrier, and 3-schema audit model |
| [3-Tier Safe Testing & Incus Lab](docs/testing.md) | Unarmed workstation tests + disposable **Incus** Ubuntu KVM VM runbook (`tools/incus_lab.sh`) |
| [Harness Benchmarking](docs/harness-benchmark.md) | Evaluating `AIMO-Orchestrator`, `Hermes`, `Pi`, `Codex` inside the invisible box + Trust Scorecard spec |
| [Enterprise K8s Deployment](docs/k8s-deployment.md) | Promoting from workstation to corporate Kubernetes + local GPU AI server + `Cilium` + `OTel`/SIEM |
| [Agent Collaboration Rules](AGENTS.md) | Modern local **Git worktree** protocol (`tools/wt.py`) + Anti-Yak-Shaving Contract |
| [Visual Prompt Pack](docs/visual-prompts.md) | Master Nano Banana (3 / Pro) prompts for all 3 architecture diagrams |
| [Security Boundaries](SECURITY.md) | Trust boundaries, non-goals, and safe disclosure rules |

### Machine-Readable Contracts & Legacy Traceability
- **v1 Audit, Decision & Receipt Schemas:** [audit_event.schema.json](contracts/audit_event.schema.json) · [decision.schema.json](contracts/decision.schema.json) · [action_receipt.schema.json](contracts/action_receipt.schema.json)
- **Policy & Harness Contract:** [sandbox.json](policy/sandbox.json) · [harness.md](contracts/harness.md)
- **Full Legacy Traceability (58 tasks, 56 decisions, 49 controls):** [backlog.md](docs/backlog.md) · [decisions.md](docs/decisions.md) · [validation.md](docs/validation.md) · [operations.md](docs/operations.md)
