# AI Agent Sandbox — Canonical Engineering & Multi-Agent Rules

This file is the **single source of truth** for all human contributors and all four AI developers on this repository:
- **ChatGPT 6.3 Astra** (OpenAI Codex — auto-reads `AGENTS.md`)
- **Claude Opus 5.5** (Claude Code — auto-reads [CLAUDE.md](CLAUDE.md) → `AGENTS.md`)
- **Gemini 4 Neon** (Google Antigravity — auto-reads `AGENTS.md` + `.agents/skills/`)
- **Qwen4-35B-A3B** (VSCode / Cline — auto-reads `.clinerules/01-project.md` → `AGENTS.md`)

---

## 1. Team Topology & Cross-Model Security Review

Full operating playbook: [docs/TEAM.md](docs/TEAM.md) · Active assignments: [docs/SPRINT.md](docs/SPRINT.md).

| Role | Developer | Primary Strengths |
|---|---|---|
| **AI Lead / Release Authority** | **Tatu (Owner)** | Owns `master`, architecture decisions, task assignment, merges (`--no-ff`), security sign-off, and review tie-breakers. |
| **Principal Architect & Integrator** | **Gemini 4 Neon (Antigravity)** | System architecture, cross-cutting slices, integration checks, documentation, Nano Banana visuals, sprint coordination. |
| **Systems & Security Implementer** | **Claude Opus 5.5 (Claude Code)** | High-leverage core implementation (gateway, attestation, `seccheck` receiver, runtime debugging) and deep peer review. |
| **Adversarial Security Auditor & Verifier** | **ChatGPT 6.3 Astra (Codex)** | Ruthless threat-model code review, strict contracts/schemas, concise exploit reproducer tests (`<=150 LOC`) against real code. |
| **Scoped Feature & Tooling Developer** | **Qwen4-35B-A3B (VSCode / Cline)** | Well-scoped modules with explicit file boundaries, export/CLI tooling, benchmark fixtures, fast zero-cloud-cost local iteration. |

**Mandatory Cross-Model Review Rule:** No model approves its own security-critical code. Every slice in `docs/SPRINT.md` names an **Author** and a distinct **Adversarial Reviewer** who audits using `.agents/skills/security-review/SKILL.md`.

---

## 2. Local Git Worktree Protocol (No `.bundle` / `.zip` Sneaker-Net)

All four developers work locally against **one shared Git repository** via sibling worktrees created from a green `master`:

```bash
python3 -B tools/wt.py create m1-gateway        # -> ../agent-sandbox-poc-m1-gateway (feat/m1-gateway)
python3 -B tools/wt.py list
python3 -B tools/wt.py check m1-gateway         # verify clean, linear, whitespace-clean slice
python3 -B tools/wt.py remove m1-gateway        # safe cleanup after merge to master
```

### Per-Session Rules
1. Verify your worktree & branch before editing: `git rev-parse --show-toplevel`, `git branch --show-current`, `git status --short --branch`.
2. Edit **only** the file paths assigned in your task card (`docs/tasks/<slice>.md`). Never edit `master`, sibling worktrees, `.git/config`, hooks, or unrelated modules.
3. If a shared contract (`contracts/`, `policy/`) needs a change, stop and propose a minimal prerequisite commit on `master` to the owner first.
4. Run `make check` locally before handoff (plus Tier-2 Docker tests when touching runtime slices).
5. Stage files explicitly by name (`git add -- <files>`), verify `git diff --cached --check`, commit with milestone prefix (e.g. `[M1 gateway] ...`), and follow `.agents/skills/slice-handoff/SKILL.md`.

> **Trust boundary:** Local Git worktrees share `.git` and your OS UID. They are strictly for **trusted coding agents building the sandbox**. Never point an untrusted or benchmarked target agent at a Git worktree — target agents always run inside the isolated sandbox container.

---

## 3. Ten Non-Negotiable Cybersecurity Invariants

Maintain state-of-the-art agentic security rigor across every slice:

1. **I1 · Zero real provider keys inside the sandbox:** Stage 1 uses single-run revocable virtual keys (`sk-sbx-...`) unconditionally redacted by the gateway; Stage 2 supports UID-isolated Auth Sidecars (`JWT` outside agent container).
2. **I2 · Untrusted output never drives security decisions:** Agent `stdout` (`trust: "self-reported"`) is diagnostic only.
3. **I3 · External pre-key isolation attestation:** Verify mounts (including `/proc/*` read-only masks), caps `0`, `NoNewPrivs=1`, `Seccomp=2`, UID, and IPv4+IPv6 routes externally before agent execution.
4. **I4 · Causal Evidence Barrier (pre-first-byte):** Gate **both** non-streaming and SSE streaming responses before byte 1; sensor outage fails closed (`503`).
5. **I5 · Strict input & budget validation:** Reject negative/zero/bool/float `max_tokens`, unknown fields, duplicate JSON keys, oversized bodies, and provider-side fetch/MCP tools.
6. **I6 · Blocking DLP & zero silent failover:** Verified secret patterns block by default; unavailable local AI backend fails closed rather than routing to cloud.
7. **I7 · Strict 3-schema separation & least-privilege enforcer:** Keep `sandbox.audit.v1`, `sandbox.decision.v1`, and `sandbox.action_receipt.v1` distinct (`D56`); Collector and SIEM never hold container/cluster kill rights (`D44`).
8. **I8 · Safe untrusted filesystem handling:** Freeze writers before inspection; use `O_NOFOLLOW` + `dirfd`-pinned reads; reject symlinks, hard links, special files, and ambiguous names.
9. **I9 · Crash-safe fail-closed state:** Storage/queue errors never mask a critical `STOP_AND_QUARANTINE`; `AS-100` requires `>=3` *distinct* high-severity rule families within 120 s (`D25`).
10. **I10 · Honest verification claims:** Never set `runtime_verified=True` or open release gates from synthetic unit tests alone (see [SECURITY.md](SECURITY.md)).

---

## 4. The Anti-Yak-Shaving Contract

1. **Ship real roadmap progress:** Every commit must close an item in [docs/ROADMAP.md](docs/ROADMAP.md) (M0–M4) or fix a verified bug (`F01`–`F12`) against real code/runtime.
2. **No offline mock spirals:** Never build multi-thousand-line offline state machines for missing runtimes (`runsc`, `Cilium`, KVM). Test real runtime behavior in the disposable Incus VM (`tools/incus_lab.sh`, see [docs/testing.md](docs/testing.md)).
3. **Proportional tests & fast feedback:** Keep Tier-1 `make check` under 5 s; adversarial review reproducers stay concise (`<=150 LOC`) against real code.
4. **Max 2 review cycles:** Only `CRITICAL` and `HIGH` findings block merge. After 2 review iterations, escalate immediately to Tatu (Lead) for a binding decision.

---

## 5. Forbidden Git & Hygiene Actions

- Never run `git add .`, `git reset --hard`, `git clean -fd`, or force-push.
- Never commit real API keys, corporate credentials, raw prompts/transcripts, `.sqlite`/`.db` files, `.bundle`/`.zip` archives, or personal host paths.
- Archived W02 history (`archive/w02-offline-experiments`, `archive/w02-qwen-q3c`) is read-only; do not revive W02 offline probe tracks.
