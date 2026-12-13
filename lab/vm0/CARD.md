# VM-0a · first real pair · operator card

**Status 13.12.2026: offline model only. No launcher exists and none is approved.** This card says what a separately reviewed launcher would have to do to collect one fixed `idle` and `erofs` pair on Linux x86-64. It also lists what blocks the run and which measurements separate a broken setup from a repeatable runtime limitation. Every model result keeps `runtime_verified`, `release_enabled` and `advance` false and `completeness` UNPROVEN.

**Review hold.** The current single-peer fixture and combined PREFLIGHT and RUN_CASE verbs are synthetic only. A future adapter must interlock each operation before dispatch and preserve on uncertainty. The controller must bind a reservation separately from the received evidence. See [the W02 review](../../reviews/w02-vm0a/README.md).

## Before anything starts

1. A reviewed launcher that sends only `lifecycle.VERBS`: LOOKUP_ABSENT, CREATE, INVENTORY, CHECK_MANAGEMENT, CUT_AND_VERIFY_ISOLATION, PREFLIGHT, RUN_CASE, COLLECT and PRESERVE. It has no delete, stop, purge or cleanup verb. After CREATE every request carries the immutable ID. On any failure allow local PRESERVE only. Keep the existing private evidence without contacting the guest again. Treat any later collection record as an unsafe transition.
2. An external approval record for release-20261207.4 x86-64. It lists the archive SHA-512 and every member with type, mode, size and SHA-256, including `runsc`, `gvisor-bin/gvisor_sentry` and `gvisor-bin/gvisor-sentry-prewarmer`. The bucket and its GitHub mirror are one origin.
3. A fresh guest name never used before, a controller owner nonce, a pinned host key and separate internet and management interfaces. Both address families must have a positive control before the cut.
4. A reviewed way to read the sandbox's real mount table for `/ro`. The OCI spec alone does not prove the mount.
5. Private storage for raw frame windows. Only `summary.summarize` output leaves the lab.
6. A reviewed staging step that places the approved archive and the fixed canary in the guest while it is still online. VM-0a does not model this step. PREFLIGHT verifies the result only after the cut, and each case checks that the started workload is `/canary` in the planned mode.

## One pair

| Stage | Request | Evidence to record | Blocks on |
|---|---|---|---|
| absent | LOOKUP_ABSENT(name) | definitive not-found and a complete listing | found, error, timeout, contradiction |
| created | CREATE(name, nonce) | status ok, rc 0, lookup with UUID, nonce, host key | collision, failure, no result, reused ID, foreign nonce |
| inventory | INVENTORY(id) | one owned overlay, read-only unowned base, two NICs | extra or foreign disk, writable base, changed ID or owner |
| management | CHECK_MANAGEMENT(id) | SSH rc 0, pinned key, guest VM ID equals UUID | any mismatch |
| isolation | CUT_AND_VERIFY_ISOLATION(id) | literal v4 and v6 probes connect, hypervisor link down, no forwarding for either family, healthy management afterwards, ENETUNREACH or EHOSTUNREACH | exit 255, missing tool, DNS, TLS, timeout, any connection |
| preflight | PREFLIGHT(id) | manifest equals approval; only then `--version` and `trace metadata` | any mismatch means no runsc invocation, cleanup included |
| case ×2 | RUN_CASE(id, idle / erofs) | env `PATH` only, required flags, exact session with both ignore settings off, state created, one expected connector, handshake 1, verified process handoff, one `Default` session with one remote sink, zero counters, then start, markers, pause-drain-list-drain-resume, read-only mount, unchanged canary hash | any startup fact, unclean cut, wrong pattern |
| collection | COLLECT(id) | only once after a successful pair, guest manifest hash equals host copy hash, no extraction | transport error, mismatch |
| preservation | PRESERVE | digests of every observation, VM and disks kept | always the last step |

## Setup failure or runtime limitation?

- **Fix the setup** when the attempt blocks before the cases, startup is not READY, a negative control fails for the wrong reason, a marker is missing, a cut is INVALID, ASYNC, LOSSY or EMPTY, or the mount or hash check fails. None of these decides the runtime choice.
- **Candidate runtime limitation** only when every setup fact is healthy and both markers appear in every window, but the denied open pair is still missing. Start with three such pairs, then the 10 + 10 + 10 matrix. Repeated loss in this state points to the D1 comparison.
- **Observable, unproven** when the denial is seen and the cuts are clean. Continue the bounded observation work. D54 and D57 stay open.

## Measure in the first real run

Measure the connector at setup and the event producer separately. Pod-init connects before the sandbox process exists and transfers the descriptor. Record the approved binaries, process lifetimes, handoff and event origin independently. An unknown identity blocks the trial. A connector match alone cannot establish the sender. Sender observations available only after start cannot retroactively authorize that start. Record the raw `exit.result` of the denied open (0 or −1) with errno 30. Keep any additional startup frames for profile review. Record cut timings as observations only.

## Not covered here

The 10 + 10 + 10 matrix, induced loss and the 100-cut load series are deferred. Not claimed: an ftruncate test (the named requirement is UNMET and raw 76/77 is untested), a final acknowledgement, a real STOP, a closed D54 or an approved D57.

Offline checks: `python3 -B -m unittest discover -s tests -p 'test_vm0_*.py' -v` and `python3 -B -m lab.vm0.offline`.
