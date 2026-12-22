---
name: slice-handoff
description: >-
  Standardized pre-handoff verification and reporting procedure when finishing
  a feature worktree slice (feat/<slice>) for cross-model review and owner merge.
---

# Handoff of a slice

## 1. Is it clean?

```bash
git branch --show-current
git status --short --branch
git diff --stat master..HEAD
git diff --check master..HEAD
```

- Every changed path is in the brief, and none is frozen (`AGENTS.md` §4 #1).
- No temporary files, `.sqlite`/`.db` files, secrets or personal host paths.
- The history is linear, without merge commits.

## 2. Does it work?

- `make check` passes.
- The tests of the part pass with `-v`.
- Runtime, gateway, export or runner code: a short (`<=50 LOC`) unmocked test across modules, `make test-docker` or a live VM command. Write "not run" for everything that did not run.
- Every new guard and negative test has failed once: break on purpose what it protects, and name the break in the report.
- After a deletion, `python3 -B -m tools.covered master` finds no line that has lost its last test.

## 3. Is it easy to find?

- The guides describe the new state. New evidence is in `docs/results/` with an entry in its `README.md`.
- A live study names the client's version and API, the sampling that really applied, the reuse of the cache, the limits, and the stage at which a run failed.
- What the next slice needs to know is in `docs/LESSONS.md`, in two sentences.

## 4. Report

Short, without raw logs or secrets. After a push, look up the CI run for this commit as described in [Offline contracts](../../../AGENTS.md#offline-contracts) and update the report when it ends.

- **Slice:** roadmap row and branch, and the findings it closes
- **Author:** tool and model
- **Commit:** full SHA
- **What it does, and which live run it makes possible.** Keep observed and planned apart.
- **Files:** with net lines. Explain the scope above 500 net lines of product code.
- **Checks:** exact commands, numbers, and the unmocked output or "not run"
- **Review:** the kind it needs (check or attack), reviewer and verdict, or pending
- **CI:** branch, full SHA, run URL, status and conclusion, or pending with the reason
- **Invariants:** which of `I1`–`I10` it touches, and the negative tests for them
- **Open risks**
- **Next reviewer:** one other model
