---
name: slice-handoff
description: >-
  Standardized pre-handoff verification and reporting procedure when finishing
  a feature worktree slice (feat/<slice>) for cross-model review and owner merge.
---

# Slice Handoff Checklist

Execute these steps before handing off any `feat/<slice>` worktree to the reviewer and owner (Tatu):

## 1. Scope & Cleanliness Verification
```bash
git branch --show-current
git status --short --branch
git diff --stat master..HEAD
git diff --check master..HEAD
```
- Confirm every modified path belongs to your assigned scope and touches **zero frozen Stage-2 paths** (`k8s/`, `gateway/stage2.py`, `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`).
- Note net product diff LOC (no hard cap, but justify scope if `> 500 LOC` net product code per `AGENTS.md` §4 #2).
- Confirm zero untracked temp files, `.sqlite`/`.db` artifacts, secrets, or personal host paths are staged.
- Confirm linear commit history on `feat/<slice>` (no merge commits).

## 2. Local Automated Verification
- Run `make check` (all Tier-1 unit, contract, worktree, and link tests + HTML roadmap build must pass, typically in about 5 seconds).
- Run your slice's dedicated test module(s) with `-v`.
- Execute and paste output from at least one concise (`<=50 LOC`) **unmocked** cross-module smoke test (or `make test-docker` / live VM command) for runtime/gateway/export/runner slices. Say `"not run"` for anything not executed.

## 3. Handoff Report Template
After publication, look up the feature branch push for the reported HEAD per [Offline contracts](../../../AGENTS.md#offline-contracts). Update the local review handoff when the run finishes.

Output this concise summary (do not paste raw logs or secrets):

- **Slice & Task ID:** M3 row in `docs/ROADMAP.md` §5.6 and branch
- **Live Run Unblocked:** name the harness, native API, scenario and pilot or tagged run. Separate observed results from planned runs.
- **Author Agent:** e.g. `Antigravity (Gemini 4 Neon)`
- **HEAD Commit:** full 40-char SHA
- **Flaws / Audit IDs Closed:** e.g. `CBN-03, FBL-04`
- **Files Changed:** brief bullet list with net LOC (justify scope if `> 500 LOC` net product code)
- **Verification Executed:** exact commands + test counts + unmocked proof output (or `"not run"`)
- **Peer review** — reviewer and verdict or pending
- **GitHub Actions** — branch, full SHA, run URL, status and conclusion, or pending with reason if unpublished or unavailable
- **Security Invariants Checked:** list verified `I1`–`I10` items and negative tests added
- **Deferred / Open Risks:** anything explicitly outside this slice's scope
- **Recommended Next Reviewer:** single cross-model peer (`Author != Reviewer`, 2-agent default loop)
