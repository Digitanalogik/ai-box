# W02 · VM-0a v2 · controller reservations and sender identity

**Decision for the open question**

Keep the review branch's local PRESERVE rule. Any failed, malformed, missing, uncertain or out-of-order case ends the attempt without another guest request. Preserve the partial observations already held, including evidence of any unauthorized later action. Never collect after failure. The validated happy pair permits a single read-only collection by immutable ID. A separate diagnostic capability would require a new decision. Do not add one.

## Source and limits

Use the supplied review snapshot in a fresh directory. It contains the unchanged 7f46ec0 base, your v1 and the review corrections. The input snapshot already has the fixes. Do not reapply your v1 ZIP or replay patches. Follow AGENTS.md, SECURITY.md and docs/next/CLAUDE.md, with this v2 card taking precedence for the delivery base and file scope. The original handoff in docs/handoffs/w02/claude.md remains historical. Inspect the JSON evidence and the two small scripts in reviews/w02-vm0a. No external files are needed.

Run offline with local data and standard-library code. Do not fetch Git blobs or use network, listeners, host control, VM tools, real credentials or a real runtime. Do not run any old VM kit or change pins, policies, baseline helpers, review checks or earlier tests. The generic project review tests are permitted. All v2-specific checks must use in-memory fixtures. Keep Qwen independent.

## One bounded task

Can the controller detect that an internally coherent pair was assigned to a different reservation, including when a single connection has more than one process role?

1. **Separate authorities.** Add a pure final verifier at `lab.vm0.bound.assess(attempt, raw_windows, plan, receipt)`. This entry point receives a complete simulated attempt. Treat the independent plan and receipt as distinct synthetic inputs. Read `reviews/w02-vm0a/bound_checks.py` for their exact v1 fixture shapes. Validate complete types, keys, lengths, matching sets, distinct identities and immutable arguments. Bind the attempt, allocated VM ID, nonce, host key, approval digest, target digest and both cases to the plan. Then bind the private windows, their byte and frame counts and the copy receipt to that same plan. Reject extra or missing windows. Compare integer fields strictly, including booleans. Reuse existing local validation. A valid local pair alone grants nothing. Return a lifecycle-shaped result usable by summary.summarize. Any mismatch is BLOCKED with an allowlisted reason and zero guest actions. No false preservation acknowledgement.
2. **Respect time.** Declare how the controller reserves identifiers first and binds the later allocation before the cases. Reserve window references before capture. The independent capture adapter computes the actual frame hashes only after capture. Collection hashes are likewise later measurements. Never manufacture the expected plan or an independent receipt from the observations being judged. The final verifier does not authorize collection retroactively. Model a pure prefix check and test it separately so a preflight failure prevents any modeled runtime purpose and an unverified start prevents the case. A correctly matched local pair and a fresh ownership check are required before collection. Model only. No new launcher.
3. **Distinguish roles.** The pinned pod-init setup connects and handshakes before the sandbox process exists. The file descriptor is donated to the sandbox. Model the registered connector, the permitted transfer and expected event producer separately. Use separate synthetic records and expected identities, including process lifetime, not a bare PID or a self-report. Do not replace the sentry check by a runsc check. In a separate pure test allow the declared transfer only. Reject the cases of a connector alone, a wrong sender with the same UID, a reused PID from a different lifetime, an unbound handoff and a missing sender observation. Account for the fact that the first data frame can arrive only after workload start. Pre-start evidence and post-start attribution need their own results. Keep that experiment distinct from the final binding fixture. The legacy single-peer fixture is test data. No claim of live verification.
4. **Report boundaries.** Return a concise operator-card correction for the future experiment. Cover staged checks, canary executable vs read-only target digests, safe local preservation, fixed endpoints on both sides of the network cut, non-forwarding management, authenticating the plan and the observer, how to measure the real process chain, and how to keep timeouts distinct from proof of absence. Raw windows remain private. All five offline invariants stay unchanged. Document any other gaps without expanding this task.

## What to run

From the repository root in the supplied snapshot, baseline `make test` should report 282. The new external check starts with exit 2. Run the following before and after the change. The existing diagnostic continues to expose the limits of local-only validation and may keep all nine local acceptances. The new bound path must pass the independent gate.

```bash
make test
make review
python3 -B -m lab.vm0.offline
PYTHONPATH=. python3 -B reviews/w02-vm0a/vm0a_review.py
PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
```

The last command must run 19 cases with no failures in v2. Two distinct matching inputs must pass and 17 negative cases must be blocked. Add independent tests for your prefix and peer checks, including invalid types, cross-attempt replay and no raw data in summaries. The 19 cases are necessary and do not test the process-role experiment. Never promote v1 records to live evidence. If a design needs a new reason label or shared API, propose it separately and use an accurate existing general reason in the adapter until reviewed.

## Delivery

Add files only. Suggested paths are `lab/vm0/bound.py`, `lab/vm0/roles.py`, `lab/vm0/VM0A-V2.md`, `tests/test_vm0_bound*.py`, `tests/test_vm0_roles*.py` and `docs/handoffs/w02/claude-v2.md`. Preserve the 282 tests and all reviewed files. Report the exact review snapshot identifier from the supplied archive comment, outcomes, skipped cases and scope limits. Return only your new files at repository-relative paths with SHA256SUMS and the review snapshot identifier in the ZIP comment. No Git init for ZIP copies. No merge, push, VM or rollout. Stop for review.
