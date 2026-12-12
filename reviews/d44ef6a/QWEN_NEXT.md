# Qwen4 · Q1 follow-up and Q2 admission

Work on `feature/qwen4-local-receiver` in `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0`. Your starting commit is `d44ef6a404ed44af93de258591891dd17e89a6f3`. The Q1 acceptance suite and the 126 committed tests passed independently. The reviewer found five edge cases beyond the previous test set. Fix them before starting persistent admission. You may continue directly into Q2 when the checkpoint below passes. Deliver one bundle for independent review.

## Scope and baseline

Read `SECURITY.md`, the project decisions D14/D39/D47/D54/D55 and this review's `README.md`. Confirm root, branch, status and base. Preserve local changes. If resuming your own follow-up commits, verify the ancestry and continue from their actual state. Do not fetch a review branch. Leave master, remotes, tags, checkpoints, worktrees, policy, contracts, prior tests, docs, backlog, preflight and lab unchanged. Use synthetic records, temporary directories and standard-library code. No network, privileges, external services or agent workloads.

Edit `observe/receiver.py`, `observe/queue.py`, a small helper in `observe/` if needed, and new focused tests only. Add failing regression tests before each correction. Commit the fix with the tests. Keep the independent kit under `out/` read-only. Report any implementation constraint instead of weakening acceptance.

```bash
KIT=out/review-d44ef6a
git status --short --branch
git rev-parse --show-toplevel HEAD
make test
python3 -B "$KIT/run_review.py"
```

At the original HEAD this returns 1 solely for the follow-up group, with two controls passing and nine failures. `q2_admission.py` returns 2 pending the new interface. These are expected starting results.

## First increment · finish Q1

**Commit 1. Delivery and the read cursor (R13–R14).**

- Separate an identified and evaluated event from its storage acknowledgement. A failed write can be retried once storage recovers. An exact redelivery is a storage retry only. It must not move the watchdog, repeat policy evaluation, change original timestamps or add a new unique event. Count delivery attempts separately if useful. Keep the historical gap closed to release. Use a moving fake clock in a regression test. Keep conflicting critical events on the existing policy path after peer and schema validation.
- A failed observational read must leave the writer able to append safely or refuse further appends. Use a positional, bounded read where possible. Ensure a verified end position before writing. Test that fresh appends after read faults cannot overwrite any acknowledged prefix. Handle a failed recovery scan just as carefully. Adapt your own fault injection to the actual I/O primitive you use.

**Commit 2. Uncertain rollback, damage and limits (R15–R17).**

- Do not silently restore counters and continue when rollback also failed. Keep the writer unavailable until the physical boundary and durability have been verified. A failed truncation may leave a complete but unacknowledged row. Never accept two rows into one slot. Keep compatibility with the earlier one-slot test that retries after transient fsync errors. A later successful verified recovery before the new append is acceptable. A fresh failure during recovery keeps the queue blocked. Preserve the original and recovery errors separately.
- A damaged complete row must close the shared gate when opening the receiver. Preserve every original byte. Refuse writes to the damaged segment before any operation that could roll it back to the shorter valid prefix. Keep the existing `DurableQueue.open()` diagnostic result with `damaged=True`. Preserve evidence even when the next write fails. A new log rotation feature is outside scope.
- Apply `max_row_bytes` consistently to the serialized row excluding the newline at append, recover and replay. Report overlong unterminated material. Avoid reading the entire raw file before checking limits. Keep ordinary short torn-tail semantics. Both open and seal must convert `SaveFailure` and relevant I/O errors to a sticky gap and closed gate before propagating or returning a hold. Preserve critical STOP priority. Label damage separately from path rotation. Test failed initial directory sync and release of the writer lock.
- Keep the 126 original tests unchanged and update any stale docstrings in your touched implementation files.

**Checkpoint before Q2.** Run the command below. Require exit 0 including the frozen 126, earlier frozen 106, current tests, independent review groups, both Linux labs and 11/11 follow-up checks. Record the full checkpoint commit and results. The previous P5 tests still belong to Q2. If a necessary environment dependency blocks this checkpoint, report the specific missing evidence and hand off the completed work.

```bash
python3 -B "$KIT/run_review.py" --lab
```

## Second increment · Q2 / P5

Use one explicit local state directory per simulated host. The objective is durable admission before the very first per-job path can be opened. Keep `HostGate()` for the existing in-memory tests. For the persistent mode, the review proposes this minimal public interface.

- `HostGate.open_state(folder, create=True)` provisions a previously absent directory. Refuse an existing one without modifying it.
- `HostGate.open_state(folder, create=False)` reopens existing state and reconciles unfinished attempts before returning a usable gate. If missing, damaged or unverifiable, refuse or return a closed gate. Never silently provision on restart. A second owner must not be able to issue contradictory admissions.
- `gate.close()` is idempotent and only releases resources. The current `request`, `account`, `drain`, `suspects`, `was_affected` and `resolve` contracts remain available. Bind attempts to the trusted run identifier. Our current contract uses a fresh run ID for each attempt.
- Persist admission before returning success. Remember open attempts, active drain, suspect and affected runs and outstanding resolution across process exit. Persist an idle drain too. Unfinished runs on restart become suspects and block admission. A host whose suspects have all been accounted for stays drained until explicit resolution. Preserve affected history when healthy admission resumes. The synthetic 64-hex digest in local tests is not real operator authentication.
- Test both existing P5 interfaces. A restarted receiver opening the same unsealed journal through the original in-memory API must also close admission and identify the old trusted run. A new queue filename must never suffice to reopen the persistent host. Keep old records separate from the new session. Never rely on a singleton, ambient working directory, invented completion, or an arbitrary untrusted record to clear the host. A malformed record can cause a hold.
- A clean completed and accounted attempt must permit a healthy restart. Provide independent tests for missing/corrupt state, a second owner, and an interrupted state write. Use one narrow local mechanism and document its crash assumptions. Keep full machine power-loss proof, external attestation P4, slow-sync actuation 1.7 and the real gVisor work out of this increment.

Use small commits for the persistent lifecycle and receiver integration. Run from the repository root.

```bash
KIT=out/review-d44ef6a
python3 -B "$KIT/q2_admission.py"
python3 -B "$KIT/run_review.py" --q2 --lab
make verify
python3 -B "$KIT/prior/diagnostics.py"
```

Expect 6/6 new lifecycle cases, both earlier P5 tests, 11/11 follow-up, all existing gates and both labs. Only the documented P4 skip remains in the older Claude suite. The new interface is a review proposal. If a different contract is necessary, describe the reason and provide an adapter proposal without editing this review kit. Never mark pending tests passed.

## Handoff

Use explicit filenames when staging. Check `git diff --cached --check` and inspect staged changes before each commit. Include a clean-clone verification from the bundle if possible. No merge, push or release.

```bash
(
  set -e
  base=d44ef6a404ed44af93de258591891dd17e89a6f3
  ref=refs/heads/feature/qwen4-local-receiver
  test "$(git symbolic-ref HEAD)" = "$ref"
  git merge-base --is-ancestor "$base" HEAD
  test "$(git rev-parse HEAD)" != "$base"
  test -z "$(git status --porcelain)"
  git diff --check "$base"..HEAD
  git log --oneline "$base"..HEAD
  file="../agent-sandbox-qwen4-next-$(git rev-parse --short=12 HEAD).bundle"
  test ! -e "$file"
  git bundle create "$file" "$ref"
  git bundle verify "$file"
  sha256sum "$file"
)
```

Return checkpoint and final HEADs, per-commit scope, exit codes, lab counts, unrun checks, limitations, bundle name, size and digest. Stop for independent review. Keep task 1.6 partial and 0.6 blocked.
