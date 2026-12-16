# SESSION-AGENDAS — Audit Engagement Schedule

> Timeboxed phases for the external audit. Rules of engagement: `HANDOVER.md` §3. Process caps:
> max 2 cycles, only CRITICAL/HIGH block, owner is tie-breaker (AGENTS.md §4).

## Phase 0 — Owner preparation (before the auditor receives the pack)

Recommended sequence (Principal Architect's advice, 15.12.2026): the audit is best timed **after**
the in-review tails are closed, so the auditor gets one clean SHA:

1. ✅ Done 15.12: `feat/m4-stage2-gateway` Round-2 passed → merged (`d09a84b`, master `8e5a4e9`).
2. Remaining: receive `feat/m3-benchmark-runner` handoff → Astra review → merge GO.
3. Re-pin this pack: update SHAs in `README.md`/`STATUS-MAP.md` §C, run
   `bash docs/audit/tools/refresh_evidence.sh`, paste fresh outputs, commit `[audit] docs: re-pin`.
4. Deliver: read-only clone (or `git bundle` with SHA-256, per the `docs/next.md` delivery
   protocol), this pack, and the Phase-1 kickoff prompt below.

Alternative (audit starts now): auditor reviews frozen `master @ 8e5a4e9` and treats
`feat/m3-benchmark-runner` as an appendix (STATUS-MAP §C). Acceptable, but findings may shift after
the merge.

### Kickoff prompt template (give verbatim to the auditor)

> Read `docs/audit/README.md`, then `HANDOVER.md` → `STATUS-MAP.md` → `BLIND-SPOTS.md` →
> `SESSION-AGENDAS.md`. You are engaged read-only: you may run Tier-1 commands listed in
> `HANDOVER.md` §5 on the pinned SHA. Verify or refute every STATUS-MAP row, work through all 20
> blind spots, and deliver the six requested outputs (`HANDOVER.md` §8 a–f) in the required format.
> Synthetic data only; never run the forbidden list (§6).

## Phase 1 — Desk audit (auditor solo, ~3–5 working days suggested)

| # | Topic | Primary targets | Invariants |
|---|---|---|---|
| 1 | Threat model & decisions | `AGENTS.md` I1–I10, `docs/decisions.md` D1–D56 (challenge D1, D45, D57), `policy/sandbox.json`, `contracts/*` | all |
| 2 | Gateway | `gateway/server.py` (barrier, budget, DLP, rebuild), `gateway/store.py`, `gateway/contract.py`, `gateway/stage2.py` (on master) | I1, I4, I5, I6 |
| 3 | Observe/enforce | `observe/receiver.py`, `observe/queue.py`, `observe/collector.py`, `observe/decision.py`, `enforcer/enforcer.py` | I2, I7, I9 |
| 4 | Orchestrator & filesystem | `orchestrator/docker_driver.py`, `orchestrator/attest.py`, `export/*` (packager/diff_gate/approval), `egress/egress_proxy.py` | I3, I8 |
| 5 | Stage 2 paper | `k8s/*`, `docs/k8s-deployment.md`, `tests/test_k8s_manifests.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`, `gateway/postgres_store.py` | I7, D44 |
| 6 | Supply chain & CI | `requirements.txt`, `.github/workflows/ci.yml`, `images/`, Dockerfiles | D53 |
| 7 | Evidence honesty | `docs/ROADMAP.md` Done rows, `docs/backlog.md` gates, `reviews/*/README.md` residuals (P4, N4, Q3, S2G-*) | I10 |
| 8 | Doc/code drift | stale artifacts (BS-11), traceability semantics (BS-20), Finnish corpus (BS-07) | — |

Output: findings table + reproducer skeletons (≤150 LOC each) + per-row status verdicts.

## Phase 2 — Q&A / walkthrough session (owner + auditor, 90–120 min)

1. Findings walkthrough: CRITICAL/HIGH first, each with reproducer confirmed on pinned SHA (30 min).
2. Evidence-honesty verdict per `Done` row and per Stage Gate 0–6 (20 min).
3. Roadmap critique: M2-first vs alternatives; re-ordered P0–P2 backlog proposal; stop conditions (30 min).
4. Blind-spot additions: what the 4-AI team systematically missed (20 min).
5. Minimum credible pilot path + what stays unverified until then (10 min).

## Phase 3 — Fix verification (max 2 cycles)

1. Author fixes CRITICAL/HIGH on slices; auditor re-runs reproducers only (no new scope).
2. Owner adjudicates any disagreement after round 2; only CRITICAL/HIGH gate the audit sign-off.
3. Auditor issues final verdict: `APPROVE | REQUEST_CHANGES | ESCALATE_TO_OWNER` + residual-risk
   list feeding the next `docs/SPRINT.md` wave.
