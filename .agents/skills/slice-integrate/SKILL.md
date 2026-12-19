---
name: slice-integrate
description: >-
  Owner-authorized integration workflow triggered when the user says "GO!"
  (or "GO! <slice>") after cross-model APPROVE or owner decision on a feature
  worktree. Executes linear-check, --no-ff merge onto master, worktree cleanup,
  docs/ROADMAP.md & active docs update, make check, clean docs commit, and
  git push origin master.
---

# Slice Integration Procedure (`GO!`)

Activate this skill ONLY when **both** conditions hold:
1. A sibling worktree slice (`feat/<slice>`) has received a cross-model **`APPROVE`** sign-off (Reviewer != Author) **or** an explicit owner tie-breaker acceptance following `ESCALATE_TO_OWNER`.
2. The repository owner (Tatu) explicitly authorizes integration with **`GO!`** (or **`GO! <slice>`**).

If the target slice is ambiguous (e.g., multiple approved worktrees exist and no `<slice>` was named), stop and ask the owner to specify `<slice>`.

---

## 1. Pre-Merge Safety Checks (On `master` Only)

```bash
git rev-parse --show-toplevel
git branch --show-current        # MUST be master
git status --short --branch      # MUST have no tracked modifications
```

Verify the slice worktree is clean, linear, whitespace-clean, and conflict-free against `master`:

```bash
BASE="$(git merge-base master feat/<slice>)"
python3 -B tools/wt.py check <slice> --base "$BASE"
git merge-tree --write-tree master feat/<slice> >/dev/null
```

Check the handoff for the published feature tip's push result per [Offline contracts](../../../AGENTS.md#offline-contracts). Record unpublished work as pending.

Stop immediately if `master` has tracked modifications, the branch is not linear, or `merge-tree` reports conflicts. Leave any unrelated untracked files untouched.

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

## 3. Update `docs/ROADMAP.md` & Affected Active Documentation

1. Update `docs/ROADMAP.md` (single active English tracker per `AGENTS.md` §4 #6 — do **not** edit archived `docs/archive/m1-sprint/SPRINT.md` on routine merges):
   - Update the status, §4 next step and corresponding M3 row in §5.6. Preserve §5.5 as history.
   - Record the merge SHA and actual evidence level (Tier 1, Docker or live VM). Keep adapter implementation, pilot results and tagged runs distinct. Only mark a row done once its acceptance gate is met.
   - Record remaining blockers in §5.6. Integration does not publish a benchmark tag. Tatu owns that release step.
   - Update any closed flaw row (`F01`–`F12`) if applicable.
2. Sync any affected `ACTIVE` docs (`docs/harness-benchmark.md`, `docs/testing.md`, `docs/fi/QUICKSTART-LIVE.md`, etc.) so status notes and flags stay accurate.
3. Only link to existing files inside the repository (`tests/test_traceability.py` enforces link validity).

---

## 4. Verify, Commit Documentation & Push `master` to `origin`

```bash
make check
git add -- docs/ROADMAP.md <any other updated active docs>
git diff --cached --check
git commit -m "[<Milestone> docs] Record <slice/milestone> integration and sync docs"
PUSH_SHA="$(git rev-parse master)"
git push origin master
git status -sb
git log -n 4 --oneline
```

Confirm `make check` exits `0` (including `tools.backlog` regenerating `out/AI-Agent-Sandbox-roadmap.html`), `git push origin master` succeeds, and report merge SHA, docs commit SHA, pushed `origin/master` SHA, test count, and remaining active worktrees.

After the authorized push, verify [Offline contracts](../../../AGENTS.md#offline-contracts) for `master` at `$PUSH_SHA`, even when the docs commit follows the merge. Report the full SHA, run URL, status and conclusion. Keep integration open until that push is green.
