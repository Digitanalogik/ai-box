# External Security-Audit Handover Pack

**Prepared:** 15.12.2026 · **Prepared by:** Qwen4-35B-A3B (Cline) for owner Tatu (AI Lead) · **Intended reader:** external top-tier security architect.

This pack is the complete, honest briefing for an independent adversarial security and
development-state audit of *AI Agent Sandbox — "The Invisible Box"*. It exists so the
auditor never has to guess what is verified, what is mocked, and what is blocked — and so
the findings can flow directly into a re-ordered roadmap/backlog.

## Pinned state (re-verify with `bash docs/audit/tools/refresh_evidence.sh`)

| Ref | SHA | Note |
|---|---|---|
| `master` (re-pinned audit base) | `bd66307` *(+ this re-pin commit)* | All code tails (`gateway/stage2.py` `d09a84b`, `benchmark/runner.py` `8a7df3b`) and all 4 independent audit perspectives merged; Tier-1 `make check`: **548 tests OK in <5 s, 8 skipped** |
| Open unmerged feature branches | *(none)* | All pre-Wave-3 slices merged onto `master` |

## Reading order (4 team perspectives + 2 independent flagship audits)

1. `HANDOVER.md` + `STATUS-MAP.md` + `BLIND-SPOTS.md` + `SESSION-AGENDAS.md` *(Qwen4-35B-A3B)* — honest-state ledger, 20 blind spots, Finnish-legacy glossary, reproduction commands, and engagement schedule.
2. `ADVERSARIAL-BRIEF.md` *(ChatGPT 6.3 Astra / Codex xhigh)* — 148 verified `file:line` anchors across 54 files, 10 assurance challenges, unproven production bets, 15 grill questions, and 8 corporate promotion vetoes.
3. `REDTEAM-PERSPECTIVE-QWEN.md` *(Qwen4-uncensored — **treat as raw unverified red-team leads**)* — unfiltered in-box attacker leads (`RT-01..RT-20`); contains both genuine seam finds and known factual slips flagged during cross-review — verify claims directly against source code.
4. `PERSPECTIVE-GEMINI.md` *(Gemini #2 — 317 verified `file:line` anchors across 49 files)* — end-to-end cross-subsystem seam audit, 5 unmodeled threat classes, 7 highest-regret architectural bets, and unknown-unknowns tabletop drills.
5. `EXTERNAL-AUDIT-FABLE.md` *(Claude Fable 5.2 — flagship cold audit & retrospective, merged `883e34a`)* — empirically proven unknown unknowns (`FBL-01`..`FBL-10`), P0–P3 tiered backlog, Return-to-Reality standing orders, and draft live VM rehearsal runbook.
6. `EXTERNAL-AUDIT-CARBON.md` *(Gemini 4 Carbon — parallel flagship cold audit & retrospective, merged `f23b539`)* — empirically proven unknown unknowns (`CBN-01`..`CBN-14`, incl. multi-part DLP bypass & Incus ACL gap), P0–P3 tiered backlog, Return-to-Reality standing orders, live VM rehearsal runbook, and build-vs-adopt ecosystem reference.
7. `tools/refresh_evidence.sh` — read-only script that re-prints the pinned facts above.

## Engagement scope (owner-confirmed, 15.12.2026)

**Read-only code audit.** Full repository at pinned `master` with zero unmerged tails. The auditor may execute Tier-1 (`make check`, `make review`, targeted Python reproducers `<=150 LOC`) locally. **No VMs, no Docker, no k3s/Cilium, no network changes, no `tools/incus_lab.sh`, no `lab/vm0/`, no rejected VM-0 package scripts.** Tier-2/Tier-3 targets are documented in `HANDOVER.md` for Wave 3.
