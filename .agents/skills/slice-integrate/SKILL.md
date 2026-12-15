---
name: slice-integrate
description: >-
  Owner-authorized integration workflow triggered when the user says "GO!"
  (or "GO! <slice>") after a cross-model APPROVE verdict on a feature worktree.
  Executes linear-check, --no-ff merge onto master, worktree cleanup,
  docs/ROADMAP.md and docs/SPRINT.md updates, make check, and clean docs commit.
---

# Slice Integration Procedure (`GO!`)

Activate this skill ONLY when **both** conditions hold:
1. A sibling worktree slice (`feat/<slice>`) has received a cross-model **`APPROVE`** sign-off (Reviewer != Author).
2. The repository owner (Tatu) explicitly authorizes integration with **`GO!`** (or **`GO! <slice>`**).

If the target slice is ambiguous (e.g., multiple approved worktrees exist and no `<slice>` was named), stop and ask the owner to specify `<slice>`.

---

## 1. Pre-Merge Safety Checks (On `master` Only)

```bash
git rev-parse --show-toplevel
git branch --show-current        # MUST be master
git status --short --branch      # MUST be clean
```

Verify the slice worktree is clean, linear, whitespace-clean, and conflict-free against `master`:

```bash
BASE="$(git merge-base master feat/<slice>)"
python3 -B tools/wt.py check <slice> --base "$BASE"
git merge-tree --write-tree master feat/<slice> >/dev/null
```

Stop immediately if `master` is dirty, the branch is not linear, or `merge-tree` reports conflicts.

---

## 2. Merge & Worktree Cleanup

```bash
git merge --no-ff -m "[<Milestone>] Merge <concise slice summary>" feat/<slice>
MERGE_SHA="$(git rev-parse --short HEAD)"
python3 -B tools/wt.py remove <slice>
python3 -B tools/wt.py list
```

Never use `git merge --squash`, fast-forward, `git reset --hard`, or `tools/wt.py remove --allow-unmerged`.

---

## 3. Update Roadmap & Sprint Board

1. Update `docs/ROADMAP.md`:
   - Update the top `**Status:**` summary line.
   - Mark the integrated roadmap row `Done` with `Merged (<MERGE_SHA>)` and concise verified scope (keeping honest `I10` claims).
   - Update any closed/partially-closed flaw row (`F01`–`F12`) in Section 2 and Section 4's active worktrees note.
2. Update `docs/SPRINT.md`:
   - Update the `master @ <MERGE_SHA>` heading.
   - Mark the slice `DONE` with `Merged <MERGE_SHA>`, Author, and Adversarial Reviewer.
   - Only link to paths that actually exist in the repository (`tests/test_traceability.py` enforces link validity).

---

## 4. Verify & Commit Documentation

```bash
make check
git add -- docs/ROADMAP.md docs/SPRINT.md
git diff --cached --check
git commit -m "[<Milestone> docs] Mark <slice/milestone> Done and update sprint board"
git status -sb
git log -n 4 --oneline
```

Confirm `make check` exits `0` (including `tools.backlog` regenerating `out/AI-Agent-Sandbox-roadmap.html`), working tree is spotless, and report merge SHA, docs commit SHA, test count, and remaining active worktrees concisely.
