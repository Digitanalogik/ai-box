# Claude · C2 · independent receiver review

C1 is archived as a separate preflight candidate. Its runtime experiments are still pending. Leave that work aside for this review. Qwen owns the receiver and is assigned R13–R17, then Q2/P5. Prepare a small, independent black-box durability and decision check now, using Qwen's Q1 snapshot. It should run unchanged again on the next handoff. No development branch edits.

## Inputs

Use the supplied C2 ZIP. From its extracted root, verify `sha256sum -c SHA256SUMS`. The unmodified `source-d44ef6a/` snapshot comes from Qwen's commit `d44ef6a404ed44af93de258591891dd17e89a6f3`, tree `2feb1436a65adcba84b8b5605fb3c67ca5ef57d5`. It has no Git history. Q2 is absent. Read SECURITY.md, the decision register (D14, D39, D47, D54, D55), observe/receiver.py, observe/queue.py, observe/decision.py and tests/test_q1_*.py. In `reference/`, QWEN_NEXT.md and the existing regression checks explain work already assigned. Their instructions for writing code apply only to Qwen.

Use synthetic events, temporary files, deterministic clocks and short-lived Python children in a disposable copy. No network, runtime downloads, privileges, sandbox runs, real data, system changes, commits, pushes, or new dependencies. Do not modify the source, acceptance checks, policies or decisions. A timeout is a failed observation.

## Confirm the baseline

From source-d44ef6a/ run these separately. Record actual exit codes, causes and skips. The first three expectations below hold for this snapshot only.

```bash
python3 -B -m unittest discover -s tests
python3 -B ../reference/q1_followup.py
python3 -B ../reference/q2_admission.py
```

Expect 126 passing tests, 2 controls and 9 failures on 5 assigned issues, and exit 2 pending persistent admission. The optional Git-based integration runner needs repository history, so it is intentionally omitted. A P5 failure on this tree is known. P4, full power loss, cross-host replication and real identity verification are out of scope.

## Deliver at most six new cases

Keep the independent tests outside the source tree. Use public outcomes, journal bytes and fresh reads. Do not depend on filenames inside the host-state directory, a specific locking primitive or a specific storage engine.

1. Exercise delayed, correctly bound critical evidence after a clean observation, including a sibling admitted at the time of a later monitoring gap. Distinguish a prior review decision, a new binding decision, an actual release and an acknowledgement. Verify STOP priority. Include a negative control for a wrong epoch.
2. Combine a failed append with a later **different** valid event and a retry. Track acknowledged identities, original bytes and order, watchdog time, host state and the decision independently. A later successful store must preserve earlier uncertainty. Distinguish actual lost data from a refused retry. If ordering of previously unacknowledged events is unspecified, report the ambiguity rather than inventing a failure.
3. For the proposed Q2 interface, admit two attempts, drain, account for just one and reopen in a fresh process. Only the unresolved job should remain suspect. Both must remain affected. No new work or resolution while one is outstanding. Repeat after final accounting but before explicit resolution. End with a clean new attempt as a control.
4. For Q2, exercise two independent host directories and an overlapping second owner of one directory. A refused or read-only second owner must not change the live owner's decisions. Recovery on one host must not affect the other.

Separate always-runnable checks from Q2-only checks. Missing `HostGate.open_state` must produce a visible PENDING and a nonzero Q2 status. Do not implement the missing API or silently skip it. Avoid duplicating the eleven follow-up tests or six existing Q2 checks. Prefer fewer tests if already covered. Do not treat a syntax check on an evidence digest as proof of operator identity.

## Return

One ZIP with `c2_review.py`, a short English findings note, machine-readable results and checksums. Include two invocations from the reviewed checkout root. The default runs current checks. The `--q2` mode also requires persistent admission. Report current measurements, expected future results, unsupported cases and design questions separately. Each new failure needs an isolated reproducer and the violated requirement. Say so if there are no new failures. Stop after review.
