# External Security-Audit Handover Pack

**Prepared:** 15.12.2026 · **Prepared by:** Qwen4-35B-A3B (Cline) for owner Tatu (AI Lead) · **Intended reader:** external top-tier security architect.

This pack is the complete, honest briefing for an independent adversarial security and
development-state audit of *AI Agent Sandbox — "The Invisible Box"*. It exists so the
auditor never has to guess what is verified, what is mocked, and what is blocked — and so
the findings can flow directly into a re-ordered roadmap/backlog.

## Pinned state (re-verify with `bash docs/audit/tools/refresh_evidence.sh`)

| Ref | SHA | Note |
|---|---|---|
| `master` (audit base) | `8e5a4e9674d5d4e9dc569c613822023a92c7c123` | Includes Stage-2 gateway adapter (merged `d09a84b`); Tier-1 `make check`: **518 tests OK in ~4.6 s, 7 skipped** |
| Pack investigation base | `467b72163df146f3f2a0c418b1ab3225e6ea7662` | Pre-Stage-2-merge commit (503 tests); pack rebased onto `8e5a4e9` and re-verified 15.12.2026 |
| `feat/m3-benchmark-runner` | `5f94d19` | 1 commit, +2541 lines (2 files); in-flight, handoff + review pending (Gemini #2 author) — **last unmerged tail** |
| `feat/m4-stage2-gateway` | *(deleted)* | Merged into master as `d09a84b` (Round-1 S2G-1..3 addressed in `4f7a6b6`, Round-2 passed); code now on master — still audit it there |
| `feat/audit-handover` | this pack | docs-only branch, linear off `8e5a4e9` |

> **After `feat/m3-benchmark-runner` merges, re-pin this pack** to the new `master` SHA and re-run
> `refresh_evidence.sh` (recommended sequence, see `SESSION-AGENDAS.md` Phase 0), so the auditor
> receives a pack matching 100% the commit they get. Auditors must use **three-dot** diffs
> (`git diff master...branch`) for branch content; two-dot diffs produce phantom "deletions".

## Reading order

1. `HANDOVER.md` — engagement summary, rules of engagement, what we require from the audit,
   reproduction commands, Finnish-legacy glossary.
2. `STATUS-MAP.md` — every claim → evidence → status (the honesty ledger). Start here.
3. `BLIND-SPOTS.md` — 20 numbered gaps/blind spots, each with grilling questions.
4. `SESSION-AGENDAS.md` — timeboxed agenda for kickoff, desk audit, Q&A, and fix-verification rounds.
5. `tools/refresh_evidence.sh` — read-only script that re-prints the pinned facts above.

## Engagement scope (owner-confirmed, 15.12.2026)

**Read-only.** Full clone of `master` (now includes the merged Stage-2 adapter) + the remaining
`feat/m3-benchmark-runner` branch + complete `docs/` and `reviews/`
history. The auditor may execute Tier-1 (`make check`, unit tests) locally. **No VMs, no Docker,
no k3s/Cilium, no network changes, no `tools/incus_lab.sh`, no `lab/vm0/`, no rejected VM-0
package scripts.** Tier-2/Tier-3 targets are documented in `HANDOVER.md` for a possible later
phase but are out of scope for this engagement.
