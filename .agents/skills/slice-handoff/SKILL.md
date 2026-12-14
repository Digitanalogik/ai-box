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
- Confirm every modified path belongs to your assigned task card in `docs/tasks/`.
- Confirm zero untracked temp files, `.sqlite`/`.db` artifacts, secrets, or personal host paths are staged.
- Confirm linear commit history on `feat/<slice>` (no merge commits).

## 2. Local Automated Verification
- Run `make check` (all Tier-1 unit, contract, worktree, and link tests + HTML roadmap build must pass).
- Run your slice's dedicated test module(s) with `-v`.
- For M1.4+ Docker slices, run Tier-2 unarmed integration tests.

## 3. Handoff Report Template
Output this concise summary (do not paste raw logs or secrets):

- **Slice & Task ID:** e.g. `M1.1 / feat/m1-gateway`
- **Author Agent:** e.g. `Antigravity (Gemini 4 Neon)`
- **HEAD Commit:** full 40-char SHA
- **Flaws Closed:** e.g. `F04, F05`
- **Files Changed:** brief bullet list with purpose
- **Verification Executed:** exact commands + test counts + runtime
- **Security Invariants Checked:** list verified `I1`–`I10` items and negative tests added
- **Deferred / Open Risks:** anything explicitly outside this slice's scope
- **Recommended Next Reviewer:** cross-model peer per `docs/SPRINT.md`
