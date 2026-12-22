# Cline / Qwen4: project rules

`AGENTS.md` holds the rules for all AI developers. Follow it strictly. This page is your short checklist.

**Start**
1. Check that you are in your own worktree on `feat/<slice>`, never on `master`: `git rev-parse --show-toplevel`, `git branch --show-current`, `git status --short --branch`.
2. Read `AGENTS.md`, `SECURITY.md`, your row in `docs/ROADMAP.md`, and the line for your change in `docs/README.md`. Skip `docs/fi/` and frozen documents.
3. Run `make check` before the first edit. It has to be green.

**While you work**
- Edit ONLY the paths in your brief. The frozen paths are listed in `AGENTS.md` §4. Never touch `master`, other worktrees or `.git/config`.
- If `contracts/` or `policy/` has to change, STOP and tell Tatu the smallest change that would do.
- Build no simulators. Tests are short and fast, and test what the product really does.

**Before the handoff**
1. Run the tests of your slice, `make check`, and one short (`<=50 LOC`) unmocked test where it applies.
2. Look at `git diff --stat`. Stage files by name, NEVER with `git add .`. Run `git diff --cached --check` and commit with a prefix such as `[M3.21]`.
3. Write the report of the `slice-handoff` skill, with the CI result or "pending". Explain the scope if the slice has more than 500 net lines of product code.
