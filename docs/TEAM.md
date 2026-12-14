# AI Lead Developer Playbook — 4-Developer Multi-Agent Operating Model

This document defines the modern engineering management workflow used to coordinate **four distinct AI developers** under one human **AI Lead / Principal Engineer (Tatu)**. It is designed to scale directly from this workstation project to corporate AI-assisted software factories.

---

## 1. The 5-Person Team (1 Human Lead + 4 Specialized AI Developers)

Treating four frontier models as interchangeable generalists wastes both credits and specialized strengths. Instead, assign lanes by verified capability:

| Team Member | Tooling & Rule Auto-Load | Assigned Role | Best Used For | Guardrail |
|---|---|---|---|---|
| **Tatu (Human)** | Terminal / IDE / `master` | **AI Lead & Release Authority** | Architecture sign-off, sprint assignment, PR diff inspection, `--no-ff` merges, ADR tie-breakers, security release gates | Never delegates `master` merge authority or corporate cluster deployment blindly |
| **Gemini 4 Neon** | Google Antigravity (`AGENTS.md` + `.agents/skills/`) | **Principal Architect & Integrator** | Cross-subsystem architecture, integration glue, core Python modules, docs, Nano Banana visuals, sprint/backlog health | Must still receive cross-model security review on security-critical PRs |
| **Claude Opus 5.5** | Claude Code (`CLAUDE.md` → `AGENTS.md`) | **Systems & Security Implementer** | High-leverage core builds (Gateway, Attestation, `seccheck` receiver, K8s manifests) & runtime debugging | Preserve Opus credits: assign high-impact core implementation, never boilerplate or mock loops |
| **ChatGPT 6.3 Astra** | OpenAI Codex (`AGENTS.md` + `.agents/skills/`) | **Adversarial Security Auditor & Contract Engineer** | Ruthless threat-model PR reviews, boundary/race/SSRF/budget exploits, JSON Schemas, adversarial E2E tests | Bound by Anti-Yak-Shaving Contract: review real worktrees locally, `<=150 LOC` reproducers, max 2 rounds |
| **Qwen4-35B-A3B** | VSCode / Cline (`.clinerules/01-project.md` → `AGENTS.md`) | **Scoped Feature & Tooling Developer** | Well-specified modules with strict file ownership (Export Gate, CLI, benchmark fixtures, unit test coverage) | Always give an explicit task card (`docs/tasks/`), concrete test command, and mandatory peer review |

---

## 2. How Every Tool Auto-Discovers Project Rules

Zero copy-pasting of 150-word boilerplate prompts. Every session automatically loads the repository's rules:

```text
AGENTS.md                            # Canonical rules (auto-loaded by Codex & Antigravity)
├── CLAUDE.md                        # Thin pointer -> AGENTS.md (auto-loaded by Claude Code)
├── .clinerules/01-project.md        # Thin pointer -> AGENTS.md (auto-loaded by VSCode / Cline)
└── .agents/skills/
    ├── security-review/SKILL.md     # Cross-model adversarial cybersecurity review rubric
    └── slice-handoff/SKILL.md       # Pre-handoff checklist & structured report format
```

Launching any developer in its sibling worktree takes **one single line**:
> *"Read AGENTS.md and `docs/tasks/M1.1-gateway.md`. Verify your worktree and branch, implement the slice, pass `make check`, and prepare your slice handoff."*

---

## 3. The 5-Step AI Lead Cadence (Per Milestone Wave)

### Step 1 · Contract First (On `master`, Lead + Architect)
Before fanning out parallel workers, freeze shared interfaces (`contracts/*.json`, `policy/`, shared dataclasses) in a small green commit on `master`. Disjoint module boundaries eliminate merge conflicts.

### Step 2 · Fan-Out Sibling Worktrees (Lead)
Create one isolated worktree per slice from green `master`:
```bash
python3 -B tools/wt.py create m1-gateway
python3 -B tools/wt.py create m1-observe
python3 -B tools/wt.py create m1-export
python3 -B tools/wt.py list
```
Update [SPRINT.md](SPRINT.md) so every developer knows its exact owned paths, read-only dependencies, and assigned reviewer.

### Step 3 · Parallel Implementation (Assigned Developers)
Each developer works strictly in its own worktree directory (`../agent-sandbox-poc-<slice>`), runs `make check` locally, writes both positive and adversarial negative tests, commits cleanly, and produces a structured handoff (`slice-handoff` skill).

### Step 4 · Mandatory Cross-Model Adversarial Review (Reviewer ≠ Author)
Point a **different model** (usually Codex/Astra or Claude Code) at the same worktree in read-only audit mode:
> *"Review branch `feat/m1-gateway` against `master` using `.agents/skills/security-review/SKILL.md` and `docs/tasks/M1.1-gateway.md`. Report only verified findings tagged CRITICAL / HIGH / MEDIUM / NIT."*

- Only `CRITICAL` and `HIGH` findings block merge.
- Author fixes blocking findings on the same branch (max **2 review rounds**).
- If any disagreement remains after round 2, **Tatu (Lead)** makes a 1-minute binding decision.

### Step 5 · Lead Integration & Cleanup (On `master`)
```bash
# In main repo (master):
python3 -B tools/wt.py check m1-gateway
git diff master..feat/m1-gateway
git merge --no-ff -m "[M1.1] Merge hardened LLM Gateway" feat/m1-gateway
make check
python3 -B tools/wt.py remove m1-gateway
```
Update `docs/ROADMAP.md` & `docs/SPRINT.md`, regenerate `make backlog`, and open the next wave.

---

## 4. Why This Scales to Your Corporate AI Software Factory

Every practice above maps 1:1 to enterprise AI-assisted engineering governance:
- **Deterministic boundaries** (Git worktrees + owned paths + immutable contracts) prevent multi-agent chaos.
- **Cross-model adversarial review** catches single-model blind spots (e.g., Codex catching Claude's negative `max_tokens` bug; Gemini catching the streaming Evidence Barrier bypass).
- **Automated Tier 1 / Tier 2 / Tier 3 gates** keep human review focused on architecture and risk rather than syntax or lint trivia.
- **The Anti-Yak-Shaving Contract** guarantees high cybersecurity standards stay attached to *shippable, real-runtime systems* instead of drifting into theoretical simulations.
