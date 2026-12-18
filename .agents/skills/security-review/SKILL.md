---
name: security-review
description: >-
  Adversarial cybersecurity review rubric for AI Agent Sandbox pull requests and
  feature slices. Use when reviewing another developer's worktree branch before
  integration onto master.
---

# Adversarial Security Review Rubric

This skill governs mandatory **cross-model security reviews** (Author model != Reviewer model). Maintain state-of-the-art cybersecurity rigor **without** drifting into offline yak-shaving.

## 1. Review Procedure
1. Inspect the exact diff against `master`:
   ```bash
   git log --oneline master..HEAD
   git diff --stat master..HEAD
   git diff master..HEAD
   ```
2. Run the automated verification gate locally in the slice worktree:
   ```bash
   make check
   ```
3. Audit every changed line against the **10 Non-Negotiable Cybersecurity Invariants** in `AGENTS.md`:
   - **I1 · Zero real provider keys in sandbox:** Only ephemeral revocable virtual keys (`sk-sbx-...`) or isolated K8s sidecar JWTs; gateway unconditionally redacts platform keys.
   - **I2 · Untrusted agent output never drives control decisions:** `trust: "self-reported"` is diagnostic only; never parse agent stdout for security verdicts.
   - **I3 · Pre-key external attestation:** Mounts, caps, `NoNewPrivs`, seccomp, UID, and IPv4+IPv6 routes verified externally before execution.
   - **I4 · Evidence Barrier:** Require Collector clearance before upstream dispatch for both JSON and SSE. Unavailable monitoring fails closed (`503`) before any model response byte.
   - **I5 · Strict input & budget validation:** Reject negative/zero/bool/float `max_tokens`, unknown fields, duplicate JSON keys, oversized payloads, and provider-side fetch/MCP tools.
   - **I6 · Blocking DLP & no silent failover:** Verified secret patterns block by default; unavailable local backend fails closed rather than silently routing to cloud.
   - **I7 · 3-schema separation & least-privilege enforcer:** `audit_event`, `decision`, and `action_receipt` remain distinct; collector/SIEM hold zero kill/cluster-admin rights.
   - **I8 · Safe untrusted filesystem handling:** Freeze writers first; use `O_NOFOLLOW` + `dirfd`-pinned reads; reject symlinks, hardlinks, special files, and ambiguous names.
   - **I9 · Crash-safe fail-closed state:** Critical `STOP` decisions never hidden by storage/queue errors; distinct-family correlation (`>=3` families in 120s).
   - **I10 · Honest verification claims:** Never set `runtime_verified=True` or open release gates from unit tests alone; real kernel/runtime behavior must be verified in Tier 2/3.

## 2. Severity Classification & Reality-Reset Proportionality Gate
Apply the **Solo-PoC Threat-Model Filter** (`AGENTS.md` §4):
- **CRITICAL (Blocks merge):** Untrusted repo/prompt/harness can reach/harm Tatu's host OS or home LAN, leak real/canary secrets or `sk-sbx-*` keys past the gateway, bypass budget/freeze/quarantine fail-closed recovery, or smuggle unflagged files/symlinks/sleeper hooks past `attest`/`diff_gate`/`packager`/`verifier`.
- **HIGH (Blocks merge):** Broken acceptance gate, missing negative test at a real trust boundary, race condition losing a security event, or faking `runtime_verified`/`TRUSTWORTHY_CLEAN`.
- **MEDIUM (Fix or file follow-up):** Non-blocking maintainability, error message clarity, or performance cleanup.
- **NIT / `P3-FUTURE-VISION` (Non-blocking):** Style preference, or Stage-2/multi-tenant enterprise hypotheticals (log at most 1 line; NEVER block Stage-1/VM slices over frozen `k8s/`/`stage2.py`/`PostgresStore`/`auth_sidecar.py`/`token_review.py` or `P3` corporate controls).

For M3, use the assigned row in `docs/ROADMAP.md` §5.6 and the tagged comparison protocol in `docs/harness-benchmark.md`. On native API changes, verify the fixed host route, per-call usage, handling of incomplete streams and pre-dispatch refusals. Distinguish wrapper tests, live pilots and tagged evidence.

**Hard rules:**
- Reject any slice that modifies frozen Stage-2 paths. Do **not** block merge mechanically on LOC size; flag scope only if an unjustified `> 500 LOC` diff mixes unrelated work.
- Never demand defensive type-check golf on trusted internal Python calls; enforce validation once at real trust boundaries.
- Before issuing `APPROVE` on runtime/gateway/export/runner code, execute and paste output from a concise (`<=50 LOC`) **unmocked** cross-module smoke test (or `make test-docker` / live VM command). Write concrete reproducers (`<=150 LOC`) against real modules for any `CRITICAL`/`HIGH` finding.
- After **1 fix commit** (max 2 review rounds), escalate any remaining disagreement immediately to the owner (Tatu) for a binding decision.

## 3. Output Format
Return:
1. **Verdict:** `APPROVE` | `REQUEST_CHANGES` | `ESCALATE_TO_OWNER`
2. **Verified Checks:** exact commands run and pass counts
3. **Findings Table:** `ID | Severity | File:Line | Exploit/Failure Path | Minimal Fix`
4. **Residual Risks:** honest gaps deferred to later milestones (e.g., Tier-3 KVM or K8s)
