# Documentation Archive (Frozen Historical Eras)

> **AI Agent Rule (`AGENTS.md` §4 #6):** Skip everything under `docs/archive/` during routine slices unless explicitly tracing a legacy `D1`–`D56` decision ID or historical audit finding. Active engineering docs live in [../README.md](../README.md) and [../ROADMAP.md](../ROADMAP.md).

This directory consolidates four completed or superseded documentation eras so the active `docs/` root stays clean without losing auditability or machine-checked traceability.

---

## 1. `phase0/` — Frozen Phase-0 Finnish Baseline (`D1`–`D56`, 2026-12-12/13)

> **Machine-checked guardrail:** `phase0/backlog.md`, `phase0/decisions.md`, `phase0/validation.md`, and `phase0/results/{linux-summary,mutation-example}.json` are validated by `tests/test_traceability.py` and indexed into `out/AI-Agent-Sandbox-roadmap.html` by `tools/backlog.py`. **Do not alter their table rows.**

- **Traceability tables:** [backlog.md](phase0/backlog.md) (58 tasks `0.1`–`6.5`), [decisions.md](phase0/decisions.md) (`D1`–`D56`), [validation.md](phase0/validation.md) (49 controls `G01`–`G13`, `B01`–`B24`, `A1`–`A12`).
- **Design & early lab provenance:** [operations.md](phase0/operations.md), [synthesis.md](phase0/synthesis.md), [verification.md](phase0/verification.md), [lab-results.md](phase0/lab-results.md), [integration.md](phase0/integration.md), and [implementation-plan-v0.3.0.md](phase0/implementation-plan-v0.3.0.md) (moved from repo root with personal host paths scrubbed).
- **Phase-0 JSON fixtures:** `phase0/results/{integration,linux-summary,mutation-example}.json`.

---

## 2. `w01-w02/` — Superseded W01 & W02 Work Instructions (2026-12-12/13)

Historical pre-`tools/wt.py` parallel collaboration instructions and W02 offline experiment cards (W02 offline simulators were retired to read-only Git tags `archive/w02-offline-experiments` and `archive/w02-qwen-q3c` in `M0.1`):
- [parallel.md](w01-w02/parallel.md) + `w01-w02/parallel/` (`contracts.md`, `handoff.md`, `receiver.md`, `sensor.md`)
- [next.md](w01-w02/next.md) + `w01-w02/next/` (`CLAUDE.md`, `QWEN.md`)

---

## 3. `m1-sprint/` — Closed M1 Sprint Board & Completed Task Cards (2026-12-14/15)

Superseded by [../ROADMAP.md](../ROADMAP.md) as the single active tracker after the Reality Reset:
- [SPRINT.md](m1-sprint/SPRINT.md) — Historical log of Waves 1, 2A, 2B, M3, M4.1–M4.2, and the pre-reset audit cycle.
- `m1-sprint/tasks/` — Completed M1 task cards (`M1.1-gateway.md`, `M1.2-observe.md`, `M1.3-export.md`, `M1.4a-egress-mock.md`, `M1.4b-attest-profiles.md`, `M1.4c-images-harness.md`, `M1.4-orchestrator.md`).

---

## 4. `pre-audit/` — 2026-12-15 Pre-Audit Preparation Pack

Supporting team handover briefs and raw internal perspectives prepared ahead of the flagship cold audits ([../audit/README.md](../audit/README.md)):
- [HANDOVER.md](pre-audit/HANDOVER.md), [STATUS-MAP.md](pre-audit/STATUS-MAP.md), [BLIND-SPOTS.md](pre-audit/BLIND-SPOTS.md), [SESSION-AGENDAS.md](pre-audit/SESSION-AGENDAS.md)
- [ADVERSARIAL-BRIEF.md](pre-audit/ADVERSARIAL-BRIEF.md) (148 anchors, 15 grill questions, 8 corporate promotion veto gates)
- [PERSPECTIVE-GEMINI.md](pre-audit/PERSPECTIVE-GEMINI.md) (cross-subsystem seam analysis)
- [REDTEAM-PERSPECTIVE-QWEN.md](pre-audit/REDTEAM-PERSPECTIVE-QWEN.md) (raw red-team leads `RT-01`..`RT-20`)
- `pre-audit/refresh_evidence.sh` (read-only snapshot helper from the pre-reset base)
