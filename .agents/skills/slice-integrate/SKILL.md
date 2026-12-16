---
name: slice-integrate
description: >-
  Owner-authorized integration workflow triggered when the user says "GO!"
  (or "GO! <slice>") after a cross-model APPROVE verdict on a feature worktree.
  Executes linear-check, --no-ff merge onto master, worktree cleanup,
  docs/ROADMAP.md update, make check, and clean docs commit.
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

## 3. Update Single Active Tracker (`docs/ROADMAP.md` Only)

1. Update `docs/ROADMAP.md` (single active English tracker per `AGENTS.md` §4 #6 — do **not** edit archived `docs/archive/m1-sprint/SPRINT.md` on routine merges):
   - Update the top `**Status:**` summary line.
   - Mark the integrated `P0`/`P1`/`P2` or `M2.x` roadmap row `Done` with `Merged (<MERGE_SHA>)` and honest `I10` evidence level (`Tier-1`, `Tier-2 Docker`, or `Tier-3 Live VM`).
   - Update any closed flaw row (`F01`–`F12`) if applicable.
   - Only link to existing files inside the repository (`tests/test_traceability.py` enforces link validity).

---

## 4. Verify & Commit Documentation

```bash
make check
git add -- docs/ROADMAP.md
git diff --cached --check
git commit -m "[<Milestone> docs] Mark <slice/milestone> Done in ROADMAP"
git status -sb
git log -n 4 --oneline
```

Confirm `make check` exits `0` (including `tools.backlog` regenerating `out/AI-Agent-Sandbox-roadmap.html`), working tree is spotless, and report merge SHA, docs commit SHA, test count, remaining active worktrees, and a reminder to push `master` to `origin` (`git push origin master`).
