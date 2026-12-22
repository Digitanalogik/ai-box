---
name: ai-box-review
description: >-
  Adversarial cybersecurity review rubric for AI Agent Sandbox pull requests and
  feature slices. Use when reviewing another developer's worktree branch before
  integration onto master.
---

# Adversarial review of a slice

For reviews by another model than the author. The aim is to find what is really exploitable, not to collect remarks.

The brief says which kind of review is needed. A **check** asks whether the change does what it says. An **attack** asks whether something can get around it, so it stands or falls with "Try to break it" below.

## 1. Look

1. Read the whole change:
   ```bash
   git log --oneline master..HEAD
   git diff --stat master..HEAD
   git diff master..HEAD
   ```
2. Run `make check` in the slice's worktree.
3. Check every changed line against the ten invariants in `AGENTS.md` §3 and the matching part of `docs/LESSONS.md`.
4. **Try to break it.** Write down which ways around the protection you tried. For the gateway: a secret in every place that a request can hold text, split in every way, and calls after a stop.
5. Follow one real task from the command line to the score, and check what each part receives.
6. For another API or client: check the fixed host route, the usage of each call, incomplete streams, and refusals before the dispatch. Keep wrapper tests, live pilots and tagged evidence apart.

## 2. Weigh

`AGENTS.md` §4 #4 defines what can block:

- **CRITICAL (blocks).** Something untrusted in the sandbox can reach or harm the host or the home network, get real or planted secrets or `sk-sbx-*` keys past the gateway, get around budget, freeze or quarantine, or smuggle files, symlinks or sleeping hooks past `attest`, `diff_gate`, `packager` or `verifier`.
- **HIGH (blocks).** A broken acceptance gate, a missing negative test at a real trust boundary, a race that loses a security event, or a faked `runtime_verified` or `TRUSTWORTHY_CLEAN`.
- **MEDIUM (fix or note).** Maintainability, clear errors, performance.
- **NIT (never blocks).** Style, and Stage 2 or multi-user hypotheticals. One line at most.

## 3. Hard rules

- Reject a slice that changes a frozen path (`AGENTS.md` §4 #1).
- Size alone does not block. Name it if more than 500 net lines of product code mix unrelated things without a reason.
- Ask for no type checks on trusted internal calls.
- Every `CRITICAL` or `HIGH` finding has a reproducer (`<=150 LOC`) against the real modules.
- Before an `APPROVE` on runtime, gateway, export or runner code, run a short (`<=50 LOC`) unmocked test across modules, `make test-docker` or a live VM command, and paste its output.
- After one fix commit, or two rounds, whatever is still disputed goes to Tatu.

## 4. Report

1. **Verdict:** `APPROVE`, `REQUEST_CHANGES` or `ESCALATE_TO_OWNER`, and the kind: `check` or `attack`. If you tried no way around the protection, it was a check, and the verdict is no security approval.
2. **Covered:** what you read, ran and tried to break
3. **Not covered:** what you could not or did not check. An empty line here is almost never true.
4. **Checks:** exact commands and results
5. **Findings:** `ID | Severity | File:Line | How it fails | Smallest fix`
6. **Remaining risks**
