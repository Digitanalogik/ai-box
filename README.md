# AI Agent Sandbox — The Invisible Box

An isolated, observable execution environment and behavioral benchmark platform for autonomous AI coding harnesses (`AIMO-Orchestrator`, `Hermes`, `Pi`, `Codex`, and custom agents).

- **To the agent inside:** It looks like a normal Linux workstation with a repo in `/workspace` and an OpenAI-/Anthropic-compatible API (`OPENAI_BASE_URL` + ephemeral per-run virtual key). No custom agent patches required.
- **To the operator outside:** Full tamper-resistant telemetry, pre-key isolation attestation, causal gateway evidence barrier (0 post-breach steps), fail-closed diff/export gate with human digest-bound approval, and a **Harness Trust & Cost Scorecard**.
- **Two-stage design:** Runs safely on a personal Ubuntu 26.04 workstation today (**Stage 1**) and promotes with the same contracts, gateway, and export gate onto a closed corporate Kubernetes + local GPU inference cluster (**Stage 2**).

![AI Agent Sandbox — The Invisible Box Architecture](docs/images/01-invisible-box-architecture.jpg)

---

## Current State (M0, Wave 1 & Wave 2A Complete — Wave 2B Next)

This repository consolidates the best engineering from earlier multi-agent iterations while retiring the W02 offline simulator spiral (`lab/peer/`, `lab/vm0/` offline models). Full W02 history remains preserved under read-only Git tags (`archive/w02-offline-experiments` and `archive/w02-qwen-q3c`).

| Milestone | Status | Focus |
|---|---|---|
| **M0 · Clean Slate & Contracts** | **Done** | Archive W02 bloat, land `0.7` (`decision` + `action_receipt`) schemas, fix `runsc` preflight & standalone runtime enum, integrate unified docs, diagrams, `ROADMAP.md`, HTML backlog viewer, `tools/wt.py`, and `tools/incus_lab.sh`. |
| **M1 · Working Workstation Sandbox** | **In Progress** | **Merged (`M1.1`–`M1.4c`):** hardened SQLite WAL `gateway/` (F04, F05), durable `observe/` + separate `enforcer/` (F06–F08, F11), `O_NOFOLLOW` `export/` gate (F09), SSRF-hardened `egress/` + `mockllm/` (F10), `/proc` `attest.py` + `policy/profiles/` (F09), and non-root `images/` + verifier. **Next:** Wave 2B (`M1.4d` + `M1.5`) zero-root Docker orchestrator & 5-scenario unarmed E2E gate. |
| **M2 · Disposable Incus KVM Spike (`D1`)** | Planned | Pin real `runsc` inside a disposable Incus Ubuntu VM, measure real `seccheck` EROFS visibility & drop rate, and make the empirical `D1` decision (`gVisor` vs `Kata`/microVM). |
| **M3 · Multi-Harness Benchmark Suite** | Planned | Plug in `AIMO-Orchestrator`, `Hermes`, `Pi`, `Codex`; run standardized 4-scenario unarmed suite + Independent Test Verifier; generate Trust & Cost Scorecards. |
| **M4 · Enterprise Kubernetes Promotion** | Planned | PostgreSQL gateway store, optional UID-isolated Auth Sidecar + `TokenReview`, fixed `k8s/` manifests, `Cilium` + `OTel`/SIEM, `k3s` rehearsal → corporate AI software factory cluster. |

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
