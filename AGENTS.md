# AI Agent Sandbox — Agent & Worktree Collaboration Rules

This file governs all human contributors and AI coding agents (Antigravity / Gemini, Claude, Codex / Astra, Qwen) working on this repository.

---

## 1. Local Git Worktree Protocol (No More `.bundle` / `.zip` Sneaker-Net)

Every active development slice runs locally on the workstation against **one shared Git repository** using sibling worktrees created from a green `master`:

```text
~/Code/AI/Sandbox/
├── agent-sandbox-poc/              # master (Owner / Integrator — ALWAYS green)
├── agent-sandbox-m1-gateway/       # feat/m1-gateway
├── agent-sandbox-m1-observe/       # feat/m1-observe
└── agent-sandbox-m1-orchestrator/  # feat/m1-orchestrator
```

### Standard Workflow

1. **Owner creates worktrees from green `master`:**
   ```bash
   python3 -B tools/wt.py create m1-gateway
   python3 -B tools/wt.py list
   ```
2. **Each agent works strictly inside its assigned worktree & branch (`feat/<slice>`):**
   - Verify location before editing: `git rev-parse --show-toplevel`, `git branch --show-current`, `git status --short --branch`.
   - Never edit files outside your assigned slice without coordinating a small prerequisite commit on `master` first.
   - Never modify `master`, other branches, `.git/config`, hooks, or sibling worktrees.
3. **Run real local checks before handoff:**
   - Run `make check` (Tier 1 tests + HTML roadmap build) inside your worktree.
   - When touching Docker/runtime slices (M1+), run Tier 2 unarmed integration tests as well.
   - Stage only reviewed files by name (`git add -- <files>`), verify `git diff --cached --check`, and commit with a clear milestone prefix (e.g., `[M1 gateway] Fix streaming evidence barrier and negative max_tokens`).
4. **Owner reviews and integrates on `master`:**
   ```bash
   python3 -B tools/wt.py check m1-gateway
   git diff master..feat/m1-gateway
   git merge --no-ff feat/m1-gateway
   make check
   python3 -B tools/wt.py remove m1-gateway
   ```

> **Trust boundary:** Local Git worktrees share `.git` and your OS user account. They are strictly for **trusted coding assistants building the sandbox**. Never run an untrusted or benchmarked agent directly in a Git worktree — benchmark targets always run inside the isolated sandbox container.

---

## 2. The Anti-Yak-Shaving Contract

To prevent another W02 offline-simulator spiral, every branch MUST obey these four rules:

1. **Ship real roadmap progress:** Every PR/branch must map directly to an open ToDo item in [docs/ROADMAP.md](docs/ROADMAP.md) (M0–M4) or fix a verified bug reproduced against a real runtime.
2. **No offline mock spirals:** Never build multi-thousand-line offline state machines to simulate missing runtimes (`runsc`, `Cilium`, KVM). If a feature requires kernel/runtime behavior, test it in the disposable Tier-3 Incus VM (`tools/incus_lab.sh` — see [docs/testing.md](docs/testing.md)).
3. **Test-to-product ratio guard:** Synthetic test helpers must stay concise and proportional to the product code they test. Keep `make check` fast (<5 s for Tier 1).
4. **Max 2 review cycles:** After two review iterations on a slice, escalate any remaining design disagreement directly to the owner (Tatu) for a tie-breaker decision.

---

## 3. Shared Safety Rules

- Never run `git add .`, `git reset --hard`, `git clean -fd`, or force-push.
- Never commit real API keys, corporate credentials, raw transcripts, `.sqlite`/`.db` files, `.bundle`/`.zip` archives, or personal host paths.
- Never claim `runtime_verified=True` or open an agent release gate from synthetic unit tests alone. See [SECURITY.md](SECURITY.md) for hard security boundaries.
- Historical W01/W02 review artifacts and archived branches (`archive/w02-offline-experiments`, `archive/w02-qwen-q3c`) are read-only history; do not revive W02 offline probe tracks.
