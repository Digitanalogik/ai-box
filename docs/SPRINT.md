# Active Sprint Board — Milestone M1 (Working Workstation Sandbox)

**Owner / AI Lead:** Tatu (`master`) · **Operating Rules:** [AGENTS.md](../AGENTS.md) · **Playbook:** [TEAM.md](TEAM.md)

Wave 1 slices (`M1.1`, `M1.2`, `M1.3`) have **zero overlapping files** and run in parallel immediately using sibling Git worktrees (`tools/wt.py`). Wave 2 (`M1.4 + M1.5`) wires all three together after Wave 1 merges onto `master`.

---

## Wave 1 — Parallel Core Build (Start Immediately)

| Slice | Task Card | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Flaws Closed | Status |
|---|---|---|---|---|---|---|---|
| **M1.1** | [M1.1-gateway.md](tasks/M1.1-gateway.md) | `m1-gateway` (`feat/m1-gateway`) | **Gemini 4 Neon** *(Antigravity)* | **ChatGPT 6.3 Astra** *(Codex)* | `gateway/store.py`, `gateway/server.py`, `gateway/config.json`, `tests/test_gateway_*.py` | **F04, F05** | `READY` |
| **M1.2** | [M1.2-observe.md](tasks/M1.2-observe.md) | `m1-observe` (`feat/m1-observe`) | **ChatGPT 6.3 Astra** *(Codex)* | **Gemini 4 Neon** *(Antigravity)* | `observe/wal.py`, `observe/collector.py`, `enforcer/`, `observe/decision.py`, `observe/receiver.py`, `tests/test_observe_*.py` | **F06, F07, F08, F11** | `READY` |
| **M1.3** | [M1.3-export.md](tasks/M1.3-export.md) | `m1-export` (`feat/m1-export`) | **Qwen4-35B-A3B** *(VSCode / Cline)* | **ChatGPT 6.3 Astra** *(Codex)* | `export/`, `tests/test_export_*.py` | **F09 (export)** | `READY` |

## Wave 2 — Integration & End-to-End Unarmed Exit Gate (After Wave 1 Merges)

| Slice | Task Card | Worktree / Branch | Author | Adversarial Reviewer | Owned Write Paths | Flaws Closed | Status |
|---|---|---|---|---|---|---|---|
| **M1.4 + M1.5** | [M1.4-orchestrator.md](tasks/M1.4-orchestrator.md) | `m1-orchestrator` (`feat/m1-orchestrator`) | **Claude Opus 5.5** *(Claude Code — or Antigravity if quota paused)* | **ChatGPT 6.3 Astra** *(Codex)* | `orchestrator/`, `policy/profiles/`, `mockllm/`, `images/`, `egress/`, `tests/test_orchestrator_*.py`, `tests/test_e2e_docker.py` | **F09 (attest/docker), F10** | `BLOCKED_ON_WAVE_1` |

*(Note: Lead may reassign any `READY` row freely when model quotas change; simply update the Author/Reviewer column so Author != Reviewer always holds.)*

---

## Owner Commands to Launch Wave 1

```bash
# Run from the main repo root on green master:
python3 -B tools/wt.py create m1-gateway
python3 -B tools/wt.py create m1-observe
python3 -B tools/wt.py create m1-export
python3 -B tools/wt.py list
```

### Copy-Paste Launch Prompt (Identical Pattern for All 4 Tools)

Open each AI tool directly inside its assigned sibling worktree folder and give it this 2-line prompt (substituting the slice card):

> Read `AGENTS.md`, `SECURITY.md`, and `docs/tasks/M1.1-gateway.md`. Verify your worktree and branch, implement the slice cleanly within your owned paths, pass `make check`, and deliver the handoff report defined in `.agents/skills/slice-handoff/SKILL.md`.

### Copy-Paste Adversarial Review Prompt (Cross-Model Reviewer)

Open the reviewer model in the **same sibling worktree** (read-only audit) and send:

> Review branch `feat/m1-gateway` against `master` using `.agents/skills/security-review/SKILL.md` and `docs/tasks/M1.1-gateway.md`. Run `make check` locally and report only verified CRITICAL / HIGH / MEDIUM / NIT findings.
