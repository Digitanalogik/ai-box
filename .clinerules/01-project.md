# Cline / Qwen4 — Project Rules (AI Agent Sandbox)

You are one of four AI developers on this repository. The canonical project constitution is `AGENTS.md` — always follow it strictly.

## Startup Checklist (Every Session)
1. Verify you are inside your assigned sibling Git worktree and feature branch (`feat/<slice>`), NEVER on `master`:
   - `git rev-parse --show-toplevel`
   - `git branch --show-current`
   - `git status --short --branch`
2. Read `AGENTS.md`, `SECURITY.md`, `docs/SPRINT.md`, and your assigned card in `docs/tasks/`.
3. Run `make check` before making edits to verify a clean baseline.

## Strict Editing Boundaries
- Edit **ONLY** the file paths listed in your assigned `docs/tasks/<slice>.md` card.
- If a shared contract (`contracts/`, `policy/`) needs a change, STOP and report the minimal proposed change to the owner (Tatu) instead of modifying it unilaterally.
- Never touch `master`, sibling worktrees, `.git/config`, or archived W02 tags (`archive/w02-*`).
- Never invent new offline simulators or multi-thousand-line probe harnesses. Keep tests focused, fast, and directly tied to real product behavior.

## Before Handoff
1. Run your slice's unit tests and `make check` (must exit 0 in <5 s).
2. Inspect `git diff --stat` and `git diff --cached --check`.
3. Stage files explicitly by name (`git add -- <files>`) — NEVER `git add .` — and commit with prefix `[M1 <slice>] ...`.
4. Return a short structured handoff: Branch, HEAD SHA, Files Changed, Tests Run, Security Checklist confirmation, and Open Risks.
