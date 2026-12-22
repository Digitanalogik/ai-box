---
name: slice-integrate
description: >-
  Owner-authorized integration workflow triggered when the user says "GO!"
  (or "GO! <slice>") after cross-model APPROVE or owner decision on a feature
  worktree. Executes linear-check, --no-ff merge onto master, worktree cleanup,
  docs/ROADMAP.md & active docs update, make check, clean docs commit, and
  git push origin master.
---

Read `.agents/skills/slice-integrate/SKILL.md` in this repository and follow it. That file is the only source. This one exists because Claude Code looks for skills in `.claude/skills/`.
