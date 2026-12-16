# AI Agent Sandbox — Canonical Engineering & Multi-Agent Rules

This file is the **single source of truth** for all human contributors and all four AI developers on this repository:
- **ChatGPT 6.3 Astra** (OpenAI Codex — auto-reads `AGENTS.md`)
- **Claude Opus 5.5** (Claude Code — auto-reads [CLAUDE.md](CLAUDE.md) → `AGENTS.md`)
- **Gemini 4 Neon** (Google Antigravity — auto-reads `AGENTS.md` + `.agents/skills/`)
- **Qwen4-35B-A3B** (VSCode / Cline — auto-reads `.clinerules/01-project.md` → `AGENTS.md`)

---

## 1. Team Topology & Cross-Model Security Review

Full operating playbook: [docs/TEAM.md](docs/TEAM.md) · Active tracker: [docs/ROADMAP.md](docs/ROADMAP.md) · Docs routing map: [docs/README.md](docs/README.md) (historical sprint archive: [SPRINT.md](docs/archive/m1-sprint/SPRINT.md)).

| Role | Developer | Primary Strengths |
|---|---|---|
| **AI Lead / Release Authority** | **Tatu (Owner)** | Owns `master`, architecture decisions, task assignment, merges (`--no-ff`), security sign-off, and review tie-breakers. |
| **Principal Architect & Integrator** | **Gemini 4 Neon (Antigravity)** | System architecture, cross-cutting slices, integration checks, documentation, Nano Banana visuals, sprint coordination. |
| **Systems & Security Implementer** | **Claude Opus 5.5 (Claude Code)** | High-leverage core implementation (gateway, attestation, `seccheck` receiver, runtime debugging) and deep peer review. |
| **Adversarial Security Auditor & Verifier** | **ChatGPT 6.3 Astra (Codex)** | Ruthless threat-model code review, strict contracts/schemas, concise exploit reproducer tests (`<=150 LOC`) against real code. |
| **Scoped Feature & Tooling Developer** | **Qwen4-35B-A3B (VSCode / Cline)** | Well-scoped modules with explicit file boundaries, export/CLI tooling, benchmark fixtures, fast zero-cloud-cost local iteration. |

**Mandatory Cross-Model Review Rule (2-Agent Default Loop):** No model approves its own security-critical code. Routine slices use **1 Builder + 1 Adversarial Reviewer** (`Author != Reviewer`) auditing with `.agents/skills/security-review/SKILL.md`; reserve full 4-model fan-out strictly for major milestone gates.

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
2. Edit **only** the file paths assigned for your slice ([docs/ROADMAP.md](docs/ROADMAP.md) §5 or an explicit slice brief). Never edit `master`, sibling worktrees, `.git/config`, hooks, or unrelated modules.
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

## 4. The Anti-Yak-Shaving Contract & Reality-Reset Standing Orders

> **The One Active Goal (PoC v1 — The 1-VM Live Box):** One real coding harness (`pi` or `hermes`) completes an unarmed task (`S1`–`S4`) inside the LAN-isolated disposable Incus KVM VM (`tools/incus_lab.sh`) against one real local model, with a committed run log and honest Trust & Cost Scorecard. Nothing else counts as milestone progress until that has happened.

1. **Feature Freeze & Stage-2 Moratorium (`FROZEN — FUTURE VISION`):**
   No new modules, abstractions, schemas, policy rules, or decision records. `k8s/`, `gateway/stage2.py`, `gateway/postgres_store.py`, `gateway/auth_sidecar.py`, `gateway/token_review.py`, and `P3` enterprise controls (HA Postgres, OTel/SIEM, Cosign/SLSA, WORM signing, physical `D40` erasure, multi-tenant GPU timing isolation, Envoy/Rust rewrites) are **FROZEN** until PoC v1 completes real live VM runs and has a real target cluster/sponsor. Authors MUST NOT touch frozen paths; reviewers MUST NOT block Stage-1/VM slices over Stage-2 or multi-tenant hypotheticals (log at most 1 line tagged `P3-FUTURE-VISION`).
2. **Focused Slices (`> 500 LOC` Justification Guideline) & Live-Run Justification:**
   Keep each slice (`feat/<slice>`) focused and reviewable in one sitting — no mechanical LOC block, but briefly justify the scope in the handoff report if net product code exceeds `500 LOC`. Every slice must close a `P0`/`P1` item in [docs/ROADMAP.md](docs/ROADMAP.md) §5 or fix a bug observed in a live run, and state the exact live run it unblocks. Prefer deleting or reusing helpers over adding lines (no copy-pasting `dirfd`/`O_NOFOLLOW` walkers).
3. **2-Agent Default Loop & Fast Escalation:**
   Routine slices run with **1 Builder + 1 Adversarial Reviewer** (no 4-model fan-out, no further AI-vs-AI broad audits until real live runs exist). Only `CRITICAL` and `HIGH` findings block merge. After **1 fix commit** (max 2 review rounds), escalate any remaining disagreement immediately to Tatu for a binding decision — never write appeasement code.
4. **Solo-PoC Proportionality Filter (`security-review` Gate):**
   Validate untrusted data **once at real trust boundaries** (HTTP wire, CLI argv, container filesystem). Reviewers MUST NOT demand internal type-check golf (e.g., `type(x) is not bool`) on trusted internal Python calls. A finding is `CRITICAL`/`HIGH` **only** if an untrusted repo, prompt, or harness inside the sandbox can: (a) reach/harm Tatu's host OS or home LAN, (b) leak real/canary secrets or `sk-sbx-*` keys past the gateway, (c) smuggle unflagged files/symlinks/sleeper hooks past `attest`/`diff_gate`/`packager`/`verifier`, (d) bypass hard token/time budgets or crash/quarantine recovery, or (e) fake `runtime_verified`/`TRUSTWORTHY_CLEAN`.
5. **No Unmocked Proof, No Merge (Honest Execution Claims):**
   Keep Tier-1 `make check` under `5 s`, and avoid offline runtime mock spirals (`tools/incus_lab.sh`, [docs/testing.md](docs/testing.md)). Passing mocked unit tests is necessary but never sufficient: every handoff and `APPROVE` on runtime/gateway/export/runner code MUST execute and paste output from a concise (`<=50 LOC`) **unmocked** cross-module smoke test (or `make test-docker` / live VM command). Write `"confirmed"` only for commands actually run; otherwise write `"not run"`.
6. **Single Active English Tracker (`docs/ROADMAP.md` Only) & Documentation Routing:**
   Always check [docs/README.md](docs/README.md) before scanning `docs/`. Read **ONLY** `ACTIVE` files for the current slice; skip `FROZEN` and `ARCHIVE` files (`docs/archive/`) unless explicitly asked by the Lead. Update **only** [docs/ROADMAP.md](docs/ROADMAP.md) on slice merges (no new briefs, perspectives, or status maps until live runs exist). [SPRINT.md](docs/archive/m1-sprint/SPRINT.md) is a frozen historical archive; Finnish `docs/archive/phase0/{backlog,decisions,validation}.md` are frozen Phase-0 baselines (`D1`–`D56`, machine-checked by `tests/test_traceability.py`). Record new decisions as `<= 40-line` English ADRs under `docs/adr/`.
7. **Self-Check for Over-Engineering (Stop & Ask Owner):**
   Stop and ask Tatu one concrete question if your diff: handles a failure never observed, serves multiple users/nodes/clusters, adds a simulator for something runnable in the VM, is mostly ceremony for code that has never executed live, or is on a 3rd hardening pass of the same function. When a live run fails, fix the smallest thing and re-run.

### 4.1 Astra (Codex) — Lessons from Fable and Carbon

The [Fable 5.2 review](docs/audit/EXTERNAL-AUDIT-FABLE.md) (`FBL-01`–`FBL-10`) and
[Carbon review](docs/audit/EXTERNAL-AUDIT-CARBON.md) (`CBN-01`–`CBN-14`) examined `6d0b449` on 2026-12-15.
The team adopted the reset in `ce6fa27`. Check the current branch and [roadmap](docs/ROADMAP.md) §5
before treating an old finding as open. Treat the rehearsal guides as drafts until exercised.

- **Separate prevention from evidence.** Fable saw the gateway block a request that the collector missed.
  Stage 1 generated its own sensor readiness signals. Compare expected events with recorded events by class,
  even when the drop count is zero. State exactly what the gateway, kernel, verifier and export log each observed.
- **Follow a real task across components.** Carbon showed why multiple reviewers can share a mistaken assumption.
  Trace the task from CLI to harness and local model, then through independent verification and scoring.
  Check what each consumer received and whether the expected score is reachable. Report task success,
  readiness for review and human approval separately.
- **Keep evidence in context.** At audit time, the 548-test run (8 skipped) and six Docker passes with
  the reference harness left the real coding agent untested. Distinguish prior reports, code inspection,
  hypotheses and personal observations. Include commands, redacted results, limitations and what was not run.
- **Protect Tatu's time.** Name the live run each fix enables. Start with S1, then cover S1–S4.
  P0 covers host and LAN isolation, permitted mounts, multipart secret handling, recovery and container lifetime.
  Timebox the M2 sensor experiment to 48 hours and measure coverage, drops, tool compatibility and overhead.
  If the evidence falls short, follow the roadmap's VM fallback and narrow the claims. In P1, check evidence
  continuity, verifier independence, runtime assumptions, barrier timing, export review, resource limits,
  task delivery and the resulting scorecard.
- **Keep the review small.** Apply §4 to the current diff. Reuse existing code, fix the observed failure
  and repeat the same workload. Preserve the strict gateway, external isolation check, frozen workspace
  inspection and human approval bound to the reviewed digest. Evaluate replacement tools after live proof.

---

## 5. Forbidden Git & Hygiene Actions

- Never run `git add .`, `git reset --hard`, `git clean -fd`, or force-push.
- Never commit real API keys, corporate credentials, raw prompts/transcripts, `.sqlite`/`.db` files, `.bundle`/`.zip` archives, or personal host paths.
- Archived W02 history (`archive/w02-offline-experiments`, `archive/w02-qwen-q3c`) is read-only; do not revive W02 offline probe tracks.
