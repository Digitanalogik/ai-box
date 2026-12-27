# Claude Code: project instructions

The rules for all AI developers, loaded with this page:

@AGENTS.md

## At the start of every session

1. Read [SECURITY.md](SECURITY.md), your row in the [roadmap](docs/ROADMAP.md), and the line for your change in the [documentation map](docs/README.md). Skip `docs/fi/` and frozen Stage 2 documents.
2. Check your worktree and branch before you edit anything:
   ```bash
   git rev-parse --show-toplevel && git branch --show-current && git status --short --branch
   ```
3. Edit only the paths in the [brief](docs/TEAM.md#1-brief) of your slice.

## Your role

- **Best used for** the gateway, attestation, the `seccheck` receiver, the export gate, kernel and runtime debugging, and deep review. Save credits for this work.
- **Never approve your own security-critical code.** Prepare a short handoff with the `slice-handoff` skill, for review by another model and integration by Tatu. Claude Code is also a benchmark subject, so a model from another family reviews work on that adapter.
- **Stay on real ground.** Respect the Stage 2 freeze, keep slices small, build no offline simulator without an open row in the roadmap, and show unmocked proof before the handoff (AGENTS.md §4).
- **Report** checks, review and CI separately, as in [Offline contracts](AGENTS.md#offline-contracts).

The project skills `slice-handoff`, `ai-box-review`, `slice-integrate` (`GO!`) and `docs-update` (`DOC!`) are in `.claude/skills/` and point to `.agents/skills/`. Review a slice with `/ai-box-review`, our own rubric. The built-in `/security-review` does not know our rules.
