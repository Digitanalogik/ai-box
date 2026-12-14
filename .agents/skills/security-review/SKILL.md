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
   - **I4 · Causal Evidence Barrier (pre-first-byte):** Applies to BOTH non-streaming AND SSE streaming responses; sensor outage fails closed (`503`).
   - **I5 · Strict input & budget validation:** Reject negative/zero/bool/float `max_tokens`, unknown fields, duplicate JSON keys, oversized payloads, and provider-side fetch/MCP tools.
   - **I6 · Blocking DLP & no silent failover:** Verified secret patterns block by default; unavailable local backend fails closed rather than silently routing to cloud.
   - **I7 · 3-schema separation & least-privilege enforcer:** `audit_event`, `decision`, and `action_receipt` remain distinct; collector/SIEM hold zero kill/cluster-admin rights.
   - **I8 · Safe untrusted filesystem handling:** Freeze writers first; use `O_NOFOLLOW` + `dirfd`-pinned reads; reject symlinks, hardlinks, special files, and ambiguous names.
   - **I9 · Crash-safe fail-closed state:** Critical `STOP` decisions never hidden by storage/queue errors; distinct-family correlation (`>=3` families in 120s).
   - **I10 · Honest verification claims:** Never set `runtime_verified=True` or open release gates from unit tests alone; real kernel/runtime behavior must be verified in Tier 2/3.

## 2. Severity Classification & Anti-Yak-Shaving Cap
Classify every finding strictly:
- **CRITICAL (Blocks merge):** Security boundary bypass, secret leak, budget bypass, fail-open bug, data loss on critical alert.
- **HIGH (Blocks merge):** Broken acceptance gate, missing negative/adversarial test for a security invariant, race condition, unvalidated untrusted input.
- **MEDIUM (Fix or file follow-up):** Non-blocking maintainability, error message clarity, or performance cleanup.
- **NIT (Optional):** Style preference.

**Hard rules:**
- Write concrete reproducer tests (<=150 LOC) against the **real module** for any `CRITICAL` or `HIGH` finding — never build a separate mock framework.
- Maximum **2 review cycles** per slice. Any unresolved design disagreement after round 2 escalates immediately to the owner (Tatu) for a tie-breaker decision.

## 3. Output Format
Return:
1. **Verdict:** `APPROVE` | `REQUEST_CHANGES` | `ESCALATE_TO_OWNER`
2. **Verified Checks:** exact commands run and pass counts
3. **Findings Table:** `ID | Severity | File:Line | Exploit/Failure Path | Minimal Fix`
4. **Residual Risks:** honest gaps deferred to later milestones (e.g., Tier-3 KVM or K8s)
