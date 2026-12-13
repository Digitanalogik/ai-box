# W02 · Qwen Q3b · replay first, then time one independent stop

Use the complete bundle on a Linux host that permits local Unix listeners. Read AGENTS.md, SECURITY.md and reviews/w02/README.md. This card supersedes the earlier W02 Q3 task. The supplied full commit on integration/w02-review is your base. Use a short fresh clone and one new w02/qwen-q3b branch. Keep original work, outputs and bundles. Do not fetch any prior ZIP history. No network service, real agent or model, external calls, live VM, privileged code, runsc, host configuration, cleanup of existing files, policy or core edits, merge, tag or push.

## A · reproduce before changing the implementation

Record the branch, base hash and clean tree. Use the existing unprivileged Python environment with jsonschema. Keep the resolved socket names under the project limit of 100 bytes. Run each command separately and report every return code including failures.

```bash
git status --short --branch
git rev-parse HEAD
git merge-base --is-ancestor 4754c81ec8b777a883c90d5709378cbb95fb39b7 HEAD
make review
make compare-history
make verify
PYTHONPATH=. python3 -B reviews/4846e9c/receiver_review_0884d58.py --lab
PYTHONPATH=. python3 -B reviews/w02/owner_checks.py
python3 -B -m unittest -v reviews.w02.test_peer_check
python3 -B -m lab.peer
PYTHONPATH=. python3 -B reviews/w02/peer_check.py out/peer/evidence.json
```

The last path applies only to the first run in a clean clone. For each later run read the exact output path printed by lab.peer. A rerun uses another private directory. Preserve the first run even if red. No silent retries. Keep every per-case report, process log, host state and raw journal local. Return only the inspected sanitized summary for each stage, its SHA-256, commit, invocation and result table. If a failed summary contains free text or local paths, report only the allowlisted aggregates.

Expect 473 project tests before new work, P4 and N4 still documented in the extra suites and three expected old pin-test differences per historical suite. The reviewer could not create a pathname socket. Do not assume the integrated changes pass. Reconcile all 19 cases and the 10 separate repetition rows. Initial positive, clean reconciliation and competing-owner controls may finish open. The owner's death must finish closed even after a valid peer seal. Distinguish peer-only, persistent-owner-only and combined outcome. Count no durable receipt without a matching event, digest, sequence and committed index. A successful send and a received ACK have separate counters. No release. Require a first STOP preview on sequence 2 in critical_storage_fault. Ordinary close, timeout and a missing request must leave receiver STOP timing null. A null is expected in healthy repetitions.

If a review change regresses the positive or negative control, isolate it with a failing test and correct the implementation inside your scope first. Never edit expected outcomes, the independent checks, or OS protections to pass. If Linux capability or a shared interface prevents verification, return the precise result and any independent work. Do not describe a blocked test as green.

## B · one additional bounded experiment for 1.7

Retain the no-argument 19 + 10 baseline and v2 summary. Add a separate no-argument python3 -B -m lab.peer.stop_probe and narrowly scoped helpers. Use a synthetic fixed worker in a new child process, the existing receiver and an independent supervisor. No arbitrary commands or work input. Use a private test directory, retained child handles, pre-registered identities and bounded waits. Reuse the current wire and core. If necessary add only lab-local messages with strict validation and a regression test. A callback in the storage thread cannot be the only way to close admission.

1. With an explicit barrier, hold the receiver before a real append. Record the delay start and end separately from actual storage. Compare a healthy control, an independent stop during the delay, a lost or late acknowledgement, and a wrong-attempt acknowledgement. Also replay the critical storage-fault path and report its first correctly paired STOP preview. Never inject a fake policy STOP by calling the supervisor observation a critical event.
2. While the receiver is held, have the supervisor close a test-only grant and deny a subsequent work request. Record worker acknowledgement and independent evidence of quiescence or a retained-handle exit before releasing the barrier. A receiver timestamp, a send, an EOF and the absence of later writes do not establish worker quiescence on their own. Use a hard timeout and surface missing or contradictory evidence. Distinguish quiescence from revoking the grant. An already authorized action may finish. Count it.
3. Record observation, closure, send, receipt, verified effect, residual work, storage return and any later seal separately. Keep the supervisor responsive while a new peer stalls before HELLO or while one stream frame is partial. Check the kernel identity before waiting for a control greeting, budget all reads against an absolute deadline and keep the independent timer active. Use the same monotonic clock domain and one attempt per measurement. Null on ambiguity. Require closure during the delay under positive controls. Missing confirmation, clock contradictions, dead receiver or wrong epoch must keep the supervisor closed. No terminal release and no D6 percentile claim. Return all denominators and a small set of repeated trials. If core timing is inaccessible, document that exact gap and propose the smallest API separately.

Only edit lab/peer/, your own tests/test_peer_*.py except tests/test_peer_w02_review.py, and docs/handoffs/w02/qwen-q3b.md. Preserve the independent reviews and the old handoff. No new dependencies. Avoid unrelated refactors. The persistent owner and live peer remain separate experiments until a dedicated change can prove a common lifecycle.

## C · submit

Repeat A plus new tests and the probe after changes and in a new short clone of your bundle. Include the red/green table and unresolved questions. Stage only named files, inspect the staged diff and commit by concern. Run the following on the feature branch with a clean tree. Send Tatu the complete single-branch bundle, full base and tip, summary digests and limits. Stop for review.

```bash
(
  set -eu
  ref=refs/heads/w02/qwen-q3b
  test "$(git symbolic-ref HEAD)" = "$ref"
  test -z "$(git status --porcelain)"
  base=$(git rev-parse refs/remotes/origin/integration/w02-review)
  tip=$(git rev-parse HEAD)
  test "$base" != "$tip"
  git merge-base --is-ancestor "$base" "$tip"
  git diff --check "$base..$tip"
  git diff --name-status "$base..$tip"
  file="../agent-sandbox-w02-q3b-$(git rev-parse --short=12 HEAD).bundle"
  test ! -e "$file" && test ! -L "$file" || exit 1
  git bundle create "$file" "$ref"
  git bundle verify "$file"
  git bundle list-heads "$file"
  sha256sum "$file"
  printf '%s\n' "$base" "$tip"
)
```
