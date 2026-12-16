# W02 · Qwen · Q3 local peer and supervisor experiment

**Goal** — show what a separate process can actually confirm about the sender, the receiver and a stopped or incomplete attempt. Build a small Linux-only experiment for task 1.6 with a fixed synthetic producer. Keep all release paths disabled. This task is ready now and independent of Claude.

## Start in the new clone

Read AGENTS.md, SECURITY.md, docs/integration.md and docs/next.md. Use the complete unified master bundle and the full starting SHA supplied with it. Verify the SHA and a clean tree. The old branch ending 2e5c258 has already been integrated. Do not fetch it into the new clone. If on the agreed master commit, create `w02/qwen-receiver` with `git switch -c w02/qwen-receiver`. If already on that branch, check its base. Never reset a working tree or replace an existing branch. Keep a note of the base outside tracked code.

Run `make review` and `make compare-history` first. The integration baseline is 177 project tests plus separate review suites with two explicit limitations P4 and N4. The historical comparator lists three obsolete version fixtures per suite. If your Python changes test output formatting, report the discrepancy and compare on Python 3.12 or 3.13 where available. Do not relax the test contract.

**Only add files under** `lab/peer/`, `tests/test_peer_*.py` and `docs/handoffs/w02/qwen.md`. No shared file edits. No new dependencies, privileged operations, network services, shell command inputs, downloads, real agent or model, runtime changes, real credentials or new policy. Use only a temporary private directory and child processes of your own test. If a core change is genuinely needed, demonstrate the failing contract and describe a minimal follow-up separately. Do not copy the core into the experiment.

## Three small commits

1. **Peer identity and framing.** Add a supervisor with a fixed allowlist of test cases, one receiver and one synthetic producer in distinct processes. Spawn with fresh descriptors. The supervisor pre-registers run ID, attempt, source, epoch and expected producer identity before receiving any event. Match kernel-provided PID, UID and GID against the live process independently of message fields. Use a private pathname Unix socket in a mode-0700 directory. Prefer SOCK_SEQPACKET if peer identity is verifiable on the target. An explicitly documented local SOCK_STREAM test with SO_PEERCRED and a bounded length prefix is acceptable as a separate experiment. Do not silently downgrade transport. With a socket pair made by the parent the recorded creator may be the parent. Demonstrate the expected identity at the receiver. Check the [Linux credentials contract](https://man7.org/linux/man-pages/man7/unix.7.html). Bound every frame, read, timeout and queue. Reject duplicate keys, partial messages, unknown versions and extra descriptors before normalization. Use controller-owned identity and a receiver timestamp. Keep observation, durable acknowledgement and stop request distinct.
2. **Liveness and restart.** One explicit persistent HostGate owner at a time, using a fresh version-2 state directory. Use TrustedReceiver and the existing Session. An independent supervisor defaults to closed, watches the receiver with a monotonic deadline and can withhold new work even if storage or the receiver blocks. No busy loop. Keep the supervisor closed when the owner dies. Reopen the same directory under exclusive ownership before considering new work. Never use a fresh directory to clear an incident. Verify a fresh run ID and attempt for any allowed retry. Reconcile only through the existing account and resolve checks using synthetic evidence. Keep old attempts held.
3. **Evidence.** Add a no-argument runner `python3 -B -m lab.peer`, deterministic unit tests and bounded live subprocess tests. Report structured, sanitized results with a boolean distinguishing real IPC from mocks. Capture monotonic intervals to observation, local decision, supervisor receipt and child-exit acknowledgement independently. Record missing timings explicitly. Only signal your own disposable child by its retained process handle. Avoid time-based race tests where a synchronization point is available. If this API cannot transmit STOP before an fsync stall, report that gap, keep the supervisor closed and propose a narrow future callback. A pre-storage in-memory decision alone cannot meet an external timing target.

## Acceptance matrix

| Case | Required outcome |
|---|---|
| Expected child with two valid frames and a seal | Correct binding, one durable acknowledgement per stored identity. No release. |
| Second process with the same UID, stale epoch or wrong attempt | No trusted critical fact, no heartbeat credit, visible gap and closed admission. |
| Invalid length, truncation, duplicate key, unexpected EOF or no final frame | No success by silence. Timeout or failure closes admission. |
| Exact retry after an injected storage failure | Stored once, no new liveness credit, old gap stays visible. |
| Bound critical event and correlated storage faults | STOP still visible. No false durable acknowledgement. Measure when the supervisor learns of it. |
| Receiver becomes unresponsive or exits before acknowledging | Zero new admissions before restart and reconciliation. Residual state preserved across a second restart. |
| Clean close, competing owner and explicit reconciliation | One owner only. A healthy fresh control works, an affected run stays held. |

One run of every negative case plus ten successful separate-process repetitions is the minimum evidence for this lab assignment. Report denominators, skipped cases and the maximum measured intervals. A blocked OS feature must be explicit, with a nonzero runner result and an actionable reason. Do not weaken the host to make tests pass. No claim about gVisor or production authentication.

## Return

Run the new suite, `make review`, `make compare-history` and, on a suitable unprivileged x86-64 Linux host, `make verify` and the receiver lab in docs/integration.md. Keep generated output in out/. Commit named files individually after inspecting `git diff --cached --check` and `git diff --cached`. Include the measured handoff, limitations and the base SHA. Return your HEAD separately to avoid a circular self-reference. From the project root, after committing and verifying, create a complete single-branch bundle.

```bash
(
  set -eu
  ref=refs/heads/w02/qwen-receiver
  test "$(git symbolic-ref HEAD)" = "$ref"
  test -z "$(git status --porcelain)"
  base=$(git rev-parse refs/heads/master)
  tip=$(git rev-parse HEAD)
  test "$base" != "$tip"
  git merge-base --is-ancestor "$base" "$tip"
  git diff --check "$base..$tip"
  git diff --name-status "$base..$tip"
  file="../agent-sandbox-w02-qwen-$(git rev-parse --short=12 HEAD).bundle"
  test ! -e "$file" && test ! -L "$file" || exit 1
  git bundle create "$file" "$ref"
  git bundle verify "$file"
  git bundle list-heads "$file"
  sha256sum "$file"
  printf '%s\n' "$base" "$tip"
)
```

Return the bundle and the report to Tatu. Stop before any merge, tag, push, cleanup of existing work or change to shared files.
