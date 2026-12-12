# Qwen4 · Q1 · Preserve critical decisions and their evidence

You are the sole implementer on the local receiver branch. Start Q1 now. Complete the three small commits below and return one local Git bundle for independent review. This is a bounded increment to 1.6. Q2 is a separate handoff.

## Starting point

Use `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0`, branch `feature/qwen4-local-receiver`, base `4846e9cddc473de1a163016d86ddf611359873b3`. Check the root, branch, status and HEAD before editing. If there are later commits from this same Q1 task, inspect and resume them. Preserve unrelated work and report unexpected divergence. Keep using the existing branch. There is no need to import a review branch, change Git config, install software, rebase or touch master.

Read `SECURITY.md`, `docs/architecture.md`, D14/D39/D47/D54/D55 in `docs/decisions.md` and the independent review kit under `out/review-4846e9c`. If the kit is placed elsewhere, point KIT at its actual directory. Keep the kit read-only. It runs from the project root and is outside source control.

```bash
KIT=out/review-4846e9c
git status --short --branch
git rev-parse HEAD
make test
python3 -B "$KIT/checks.py" --stage q1
```

On the reviewed base, the current 106, frozen 106 and earlier 26 checks pass. The new decisions, storage and Claude P1–P3 groups should initially fail with 3, 4 and 4 failures respectively. These failures are the work assignment. The two suites overlap. Preserve the existing tests. Add focused regression cases of your own before each fix.

## Allowed scope

Edit `observe/receiver.py`, `observe/queue.py` and add new targeted `tests/test_*.py` files. A small private helper under `observe/` is fine if needed. Keep `Session` as the single policy evaluator. Do not edit the existing tests, reviewer checks, policy, evidence samples, contracts, D1–D56, backlog, lab, preflight or gateway. Use only synthetic records and temporary files. No live agent, remote push, deployment, system changes or credentials.

## Commit 1 · R08 and R09

- The peer, epoch, binding and schema checks still come first. An exact durable duplicate is free. For an already bound and validated critical record with a conflicting event ID, the receiver must preserve the same STOP priority as `Session.ingest`. Retain the original record and distinguish the conflict as a gap. Expect AS-090 plus AS-004 or AS-005. A foreign or malformed record can never cause a STOP against this run. Preserve the earlier noncritical conflict test.
- A host drain affects every open attempt. Remember this for each affected attempt even after `account` and `resolve` permit future admissions. A sibling held because of the incident must stay HOLD on re-seal. A later valid critical fact may escalate it to STOP. Test a sibling first sealed after resolution as well. A second query about an old incident must not silently close a newly healthy host again. Keep `status()` non-binding.
- Run `python3 -B "$KIT/checks.py" --stage decisions`. All groups here must pass.

## Commit 2 · P3, P1, R11 and delivery accounting

- Keep one writer for a journal. Acquire nonblocking exclusive ownership before recovery or mutation. Release it and close the descriptor on every failed open. Test a second independent process while the first is alive and after it exits. Use the existing local filesystem model.
- Treat a short write with subsequent ENOSPC separately from a full write with uncertain fsync. After a temporary partial write, restore a verifiably safe append boundary or move to a verified new segment. Preserve previously acknowledged rows. A later STOP record must be recoverable through the normal replay interface when storage is working again. A permanent write failure keeps STOP, gap and drain active and never produces a false acknowledgement.
- The one-slot case must never replay two records after a sync failure. Track physical bytes, reservations and confirmed durability separately. Do not turn a failed write into an acknowledged duplicate via `_seen`. For a transient failure before any bytes, add a retry test. Store once after repair or explicitly reject while unavailable. Do not reapply policy or refresh the heartbeat on duplicate delivery. A past gap stays a gap.
- Exercise the failure during creation of the directory entry too. Keep resource limits. A slow sync in front of STOP is a later timing issue for 1.7. Do not add a competing decision engine.

## Commit 3 · P2, R10 and R12

- Make `replay()` observational. It cannot consume the only indication of loss or change bytes. Separate recovery from reading. For a damaged complete row retain the original bytes, including the suffix. Do not treat later records as verified. Track a persistent issue within the running receiver until seal. For the existing torn-tail case preserve the `torn_bytes` signal and existing test expectations.
- In this single-file profile, at the binding decision require that the active journal still identifies the file that an independent reader would open by the registered name. An unsupported rotation, missing file or inconsistent identity blocks review and closes admission. Preserve the evidence. No log rotation feature is requested.
- Bound single-row parsing as well as read chunk size. Test an overlong line with a small configured byte limit. Avoid deleting evidence on a limit error.

## Acceptance and handoff

```bash
KIT=out/review-4846e9c
python3 -B "$KIT/checks.py" --stage q1 --lab
make verify
python3 -B "$KIT/diagnostics.py"
python3 -B "$KIT/durability_review.py"
python3 -B "$KIT/receiver_review_4846e9c.py"
```

Run the last two separately and report every result. Q1 requires the original 106 and current tests, the earlier 26, both 33-case labs, all 11 applicable checks in the new suite, and all four Claude P1–P3 checks. The two complete suites still include P5 and may exit 1 solely for that reason. P4 remains skipped. Do not claim the full gate is green. `diagnostics.py` prints observations on the model. Report any changed output. A missing lab dependency is a documented block.

Commit only reviewed files by explicit name. Run `git diff --cached --check` before each commit. Then create the bundle from the branch alone. Do not overwrite an existing file.

```bash
(
  set -e
  base=4846e9cddc473de1a163016d86ddf611359873b3
  ref=refs/heads/feature/qwen4-local-receiver
  test "$(git symbolic-ref HEAD)" = "$ref"
  git merge-base --is-ancestor "$base" HEAD
  test "$(git rev-parse HEAD)" != "$base"
  test -z "$(git status --porcelain)"
  git diff --check "$base"..HEAD
  git log --oneline "$base"..HEAD
  file="../agent-sandbox-qwen4-q1-$(git rev-parse --short=12 HEAD).bundle"
  test ! -e "$file"
  git bundle create "$file" "$ref"
  git bundle verify "$file"
  sha256sum "$file"
)
```

Report the full HEAD, per-commit changes, the two full-suite residuals with names, lab counts, bundle location, size, SHA-256 and any open issues. Stop after the Q1 handoff. No merge, tags, checkpoint cleanup, external sends or push.

**Reserved for Q2.** Durable host admission across receiver restart, including recovery before a new job path is opened, needs its own lifecycle tests and review. Do not make `HostGate()` depend on a global singleton or a process-wide path to satisfy P5. Keep 1.6 partial and 0.6 blocked.
