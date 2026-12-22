---
name: slice-integrate
description: >-
  Owner-authorized integration workflow triggered when the user says "GO!"
  (or "GO! <slice>") after cross-model APPROVE or owner decision on a feature
  worktree. Executes linear-check, --no-ff merge onto master, worktree cleanup,
  docs/ROADMAP.md & active docs update, make check, clean docs commit, and
  git push origin master.
---

# Integration of a slice (`GO!`)

Use this skill ONLY when **both** are true:
1. The slice (`feat/<slice>`) has an **`APPROVE`** from a reviewer who is not the author, **or** Tatu accepted it after `ESCALATE_TO_OWNER`.
2. Tatu says **`GO!`** or **`GO! <slice>`**.

If it is not clear which slice is meant, stop and ask.

## 1. Check, on `master`

```bash
git rev-parse --show-toplevel
git branch --show-current        # MUST be master
git status --short --branch      # MUST have no tracked modifications
BASE="$(git merge-base master feat/<slice>)"
python3 -B tools/wt.py check <slice> --base "$BASE"
git merge-tree --write-tree master feat/<slice> >/dev/null
```

Look in the handoff for the CI result of the pushed branch ([Offline contracts](../../../AGENTS.md#offline-contracts)). Record unpublished work as pending.

Stop if `master` has tracked modifications, the branch is not linear, or `merge-tree` reports conflicts. Leave untracked files alone.

## 2. Merge and clean up

```bash
git merge --no-ff -m "[<row>] Merge <short summary>" feat/<slice>
MERGE_SHA="$(git rev-parse HEAD)"
python3 -B tools/wt.py remove <slice>
python3 -B tools/wt.py list
```

Never use `git merge --squash`, a fast-forward, `git reset --hard` or `tools/wt.py remove --allow-unmerged`.

## 3. Update the documents

1. [Roadmap](../../../docs/ROADMAP.md): delete the row if its "done when" is met. Otherwise reduce it to what is still open. Move the next row up if there is room under Now. `make check` then names every place in the roadmap and in `SECURITY.md` that still mentions a deleted row.
2. [Changelog](../../../CHANGELOG.md): one line under "Unreleased", with a link to the study.
3. [Lessons](../../../docs/LESSONS.md) and the guides that the change affects, if the slice has not done it.

Say at which level the evidence was gathered: unit tests, Docker or live VM. Keep adapter work, pilots and tagged runs apart. A merge publishes no benchmark tag. Tatu does that.

## 4. Verify and push

```bash
make check
git add -- docs/ROADMAP.md CHANGELOG.md <other updated documents>
git diff --cached --check
git commit -m "[<row> docs] Record the integration of <slice>"
PUSH_SHA="$(git rev-parse master)"
git push origin master
git status -sb
git log -n 4 --oneline
```

Commit and push only if `make check` passes. After the push, look up the CI run of `master` at `$PUSH_SHA` ([Offline contracts](../../../AGENTS.md#offline-contracts)), even if the last commit only changes documents. The integration is finished when that run is green.

Report the merge SHA, the documents SHA, the pushed `origin/master` SHA, the number of tests, the CI run with status and conclusion, and the worktrees that remain.
