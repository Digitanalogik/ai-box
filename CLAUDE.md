# Claude Code — Project Instructions (AI Agent Sandbox)

This repository uses [AGENTS.md](AGENTS.md) as the single source of truth for all four AI developers (Antigravity, Claude Code, Codex, and Cline/Qwen).

## Mandatory Startup Sequence
1. Read [AGENTS.md](AGENTS.md), [SECURITY.md](SECURITY.md), and [docs/TEAM.md](docs/TEAM.md).
2. Check your exact location before editing anything:
   ```bash
   git rev-parse --show-toplevel && git branch --show-current && git status --short --branch
   ```
3. Open your assigned slice card under `docs/tasks/` (check [docs/SPRINT.md](docs/SPRINT.md) for current ownership and file boundaries).

## Claude Code Role & Credit Hygiene
- **Primary strength:** High-leverage systems & security implementation (gateway, runtime attestation, `seccheck` receiver, `O_NOFOLLOW` export gate, kernel/runtime debugging) and deep peer review.
- **Anti-Yak-Shaving Rule:** Never spend turns on offline fixture simulators or speculative abstractions not tied to an open item in [docs/ROADMAP.md](docs/ROADMAP.md). Run `make check` locally, keep commits focused, and stop cleanly after handoff.
- **Cross-Model Review Rule:** Do not self-approve security-critical merges; prepare a concise handoff (per `.agents/skills/slice-handoff/SKILL.md`) for cross-model adversarial review and owner (Tatu) integration.
