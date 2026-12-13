# W02 · Claude · VM-0a v3: ownership/2, one fresh authorization for one copy

- **Snapshot:** archive comment `bebdd7f05285c4c3359ecb0530f7e6bd90bb04b5`. Input ZIP SHA-256 `c0c18ad1ba33bdb8b9d62efdcabe4a6f2832da789bce9ed2ce114097be3793c7`, 194 entries, no unsafe paths or links. I worked in a disposable copy, with no Git initialization.
- **Card:** `reviews/w02/CLAUDE_NEXT.md`. It supersedes the earlier scopes.
- **Author:** Claude (Opus 5.5).
- **Status:** ready for review, offline only. Stopped before any merge, push, VM or rollout.
- **Files:** five new files and no edits. They are `lab/vm0/ownership.py`, three `tests/test_vm0_ownership*.py` files and this note. Standard library only. No host or guest action, listener, network access, download, installation, pin, policy change or invented crypto.
- **Decisions applied:**
  - the eleven `bound.*` and `roles.*` codes are accepted for offline diagnostics and are not touched;
  - `vm0a-ownership/1` stays an ordering fixture;
  - `prefix_gate`'s COLLECT stays advisory, and ownership/2 never reads it;
  - any earlier failure, unknown ownership, missing isolation or ambiguous partial copy ends in a local PRESERVE without a target;
  - preservation is never inferred.

## The model

| Step | Function | Record | What must hold |
|---|---|---|---|
| T3a basis | `prepare` | `vm0a-basis/1` | `prefix_gate` reached the ownership step with reservation, allocation, preflight and both captures bound, and the prefix ends with the second case. The basis recomputes the plan digest and binds attempt, name, VM ID, host key and owner nonce. It also binds the measured approval digest, the target digest, a separately reserved canary executable digest (distinct from target and approval), the pair in observed order with each private window digest, the capture receipts, the last sequence number and the digest of all evidence so far. It names no later receipt. |
| T3b challenge | `issue` + `commit` | `vm0a-challenge/1`, ledger `ISSUE` | One challenge per attempt, journaled before release. It binds the basis digest, observer and channel epoch (from trusted input), boot ID, controller instance, monotonic start and a hard deadline 5 s later. |
| T3c authorize | `authorize` | `vm0a-ownership/2` | A fresh ownership read (`vm0a-owner-read/1`) and a second isolation and management check (`vm0a-recheck/1`), both bound to the challenge digest. Each comes from the trusted observer and epoch and is received strictly after the challenge and no later than the deadline. Isolation runs through the existing `isolation.check`, with the positive control from before the cut. The authorization time must follow both responses. |
| T3d consume | `consume` + `commit` | ledger `CONSUME` | Check-and-consume on one ledger value: the matching ISSUE of this instance and boot, nothing consumed or blocked, before the deadline. Only a committed CONSUME releases the one read request `{COLLECT, VM ID, authorization and consumption digests}`. A concurrent writer makes the compare-and-swap fail. |
| T4 copy | `step` on `response` | `vm0a-copy-receipt/1`, ledger `RECEIPT` | The copy receipt echoes both digests, attempt, VM ID and plan digest, with a complete copy (`transport_rc` 0, host copy equal to the guest manifest). The accepted receipt's digest is journaled. |
| T5 appraise | `appraise` | lifecycle-shaped result | `bound.assess` is complete. The appraisal then recomputes the basis from the attempt and re-runs the authorization from the kept evidence. The ledger must verify with exactly ISSUE, CONSUME, RECEIPT for the attempt. The copy receipt must match the request, the journaled digest, the final receipt's collection and the single observed collection right after the pinned sequence. |

`step(world, event, trust)` is the pure state transition:

- phases are READY → CHALLENGED → AUTHORIZED → REQUESTED → COPIED;
- any failure goes to PRESERVE_ONLY, which every later event keeps, and the block is journaled when the ledger allows;
- events are `challenge`, `authorize`, `consume`, `response`, `lost`, `interrupt` and `restart`, with storage faults `none`, `lost_write`, `journal_ahead`, `torn` and `journal_behind`;
- a restart rebuilds the controller from the ledger alone and resumes nothing. With no entry for the attempt it starts at READY; after ISSUE, CONSUME and RECEIPT it is COPIED; otherwise it is PRESERVE_ONLY. A ledger that does not verify against its anchor is uncertain, which also means PRESERVE_ONLY.

The ledger is a hash-chained journal with a separately kept anchor. `verify` also enforces the grammar per attempt: ISSUE, CONSUME and RECEIPT in that order, all from one instance, with matching challenge, VM, boot and consumption digests and increasing times, and optionally one final BLOCK. Challenge IDs never repeat.

## Why a lost response or a restart cannot authorize a second copy

1. A request leaves only from the transition that commits a CONSUME.
2. The ledger grammar admits one CONSUME per attempt, and only after that attempt's single ISSUE.
3. A restart never resumes a challenge or an authorization.
4. A lost response, an interruption or an ambiguous receipt journals BLOCK.
5. An uncertain ledger admits no write at all.

Tests check each of these rules. In addition, `Exhaustive.test_no_reachable_trace_sends_a_second_request` explores every reachable state until nothing new appears:

- **Events:** challenges with two IDs; consume from this or another instance; lost; interrupt; restart with all five faults, switching instance; and replays of every challenge and request released anywhere.
- **Search:** the final round has 19 events, 502 states and 9,538 transitions, and finds 4 challenges and 4 requests.
- **Result:** no path sends more than one request. Every request carries the immutable VM ID and comes with a CONSUME entry whose digest it names. The positive control (COPIED) is reachable.
- **Conservative fault placement:** faults are applied after the transition that wrote, so a request released together with a write that is later lost still counts.

## Results, before and after

Both runs used a fresh copy as an unprivileged user on Linux 6.18 with Python 3.13.18 and jsonschema 4.26.0.

| Command | Before (input) | After (input + this ZIP) |
|---|---|---|
| `make test` | 340 OK | **388 OK** (+48) |
| `make review` | exit 0 | exit 0: project 388, work tree 6, suites 26, 12, 6 (P4 skipped), 11, 6, 13 (P4-class rollback skipped), 8 |
| `python3 -B -m lab.vm0.offline` | 26/26 | 26/26 |
| `reviews/w02-vm0a/bound_checks.py` | 19 cases, `failed: []` | 19 cases, `failed: []` |
| `reviews/w02/bound_mutations.py` | 3,524 BLOCKED | 3,524 BLOCKED |
| `reviews/w02-vm0a/vm0a_review.py` | identical to `after.json` | identical to `after.json` |
| VM-0a suites (`tests/test_vm0_*.py`) on Python 3.12.3 and 3.11.18 | — | 217 OK on each; gate 19/19 |

- **Duration:** `make test` takes 15–17 s, against about 9 s before. The new tests account for the difference: 0.5 s, 3.6 s and 3.4 s per file.
- **Other interpreters:** Python 3.12 and 3.11 have no jsonschema here. I ran only the VM-0a suites on them and installed nothing.
- **Not run:** `make compare-history`, because the ZIP has no Git objects; the history comparison belongs to the reviewer. Also not run: `make verify`, the receiver lab and historical wrappers.

## Tests (48)

- **`test_vm0_ownership.py` (22):**
  - the basis matches independently computed values;
  - no future receipt in the basis;
  - nothing is prepared before both captures, including when a capture receipt arrives early;
  - the separate canary digest;
  - prefix swaps;
  - unknown, duplicate and wrong-typed fields;
  - strict JSON for byte records: duplicate keys, non-canonical encodings and NaN;
  - missing observer, untrusted epoch, changed owner, stale evidence, replayed or foreign challenge, swapped case, mismatched digests and clock ambiguity;
  - 16 recheck failures;
  - payload booleans;
  - 730 odd values;
  - summaries free of IDs, digests and paths;
  - a static purity check, and that no other module imports ownership.
- **`test_vm0_ownership_ledger.py` (15):**
  - tampering makes the ledger uncertain;
  - a request is released only by commit, and forged proposals are rejected;
  - one-time consumption;
  - concurrent duplicates commit once, in both orders;
  - wrong instance, boot, time or basis;
  - impossible histories;
  - a lost response or interrupted copy, followed by every possible later event;
  - eleven ambiguous copy receipts;
  - every crash boundary with every storage fault;
  - restarts resume nothing;
  - an uncertain ledger stays uncertain;
  - trust must match the running instance;
  - failures are journaled;
  - malformed events and worlds;
  - the exhaustive search.
- **`test_vm0_ownership_appraisal.py` (11):**
  - the positive control: one copy, then preservation, complete, with `CONSUMED_ONCE` and preservation taken only from its record;
  - a completed copy survives a restart;
  - nothing handed in is believed;
  - the negative matrix: truncation, duplicate use, crash boundaries, cross-attempt swaps (another attempt's plan, receipt, challenge, copy receipt or ledger; swapped windows; an authorization for the other case order; another canary; another observer), copy receipt versus final receipt, and payload booleans;
  - 766 odd values;
  - summaries.

## What the fake cannot prove

- **Authentication.** The observer, its channel and the controller are not shown to be authentic. Observer and channel epoch are trusted test inputs; nothing is signed.
- **Atomicity and durability.** One pure value and a compare-and-swap on its anchor stand in for a store with ordered, synced writes. A consistent rollback of journal and anchor together goes undetected, the same class as the open P4 item and the skipped rollback check in `reviews/2e5c258/q2_review.py`.
- **Time.** Monotonic stamps, boot IDs and the 5 s deadline are inputs; no timer runs. A timeout is never evidence that nothing happened.
- **Freshness.** The fake cannot show that the observer read anything after the challenge, or that the challenge ID was unpredictable. Only binding and controller-side receive stamps are checked.
- **The copy.** It cannot show that the copy was read-only, complete or the only one, or that a lost response means no copy took place. That is why the only continuation is PRESERVE. The single request is the model's own emission; a lower layer that retries by itself is outside the model.
- **The canary executable digest.** It is reserved, not measured; no existing observation measures the executable.

## Remaining limits

1. Everything is synthetic. No VM, process, network, clock, store or copy was measured or touched.
2. The fresh ownership read covers VM ID, name, owner nonce and host key. Disk ownership is not re-read.
3. The recheck cannot repeat the positive control after the cut, so it reuses the reviewed one from the prefix.
4. A crash that loses the first durable write leaves no trace, whether that is the ISSUE or a BLOCK in READY. A new instance may then start at READY. That is the same as a crash before T3b, and no request can have left before it.
5. The appraisal needs the trusted configuration of the authorizing instance: observer, epoch, boot and instance.
6. The exhaustive search covers one attempt, two instances and this alphabet. Several attempts in one ledger are covered by the per-attempt grammar and unit tests, not by the search.
7. Reasons use existing general codes; specific ones are proposed below.

## Integration recommendation

Keep `prefix_gate` and `vm0a-ownership/1` unchanged as ordering checks, and let a future controller act only on outputs of `ownership.step`. That means: prepare on the T2 prefix; issue, authorize and consume through one controller-owned ledger; copy exactly once by immutable ID with a non-retrying transport; journal the typed copy receipt; and use `ownership.appraise` instead of `bound.assess` as the final offline verdict. Treat every lost response, interruption, restart or uncertain ledger as PRESERVE only, never as a reason to ask again. Before any live use, the ledger must become a real append-only store with ordered, synced writes and a monotonic anchor kept apart from the journal. The observer channel must be authenticated by something other than its payload.

## Minimal future integration changes, each for separate review

- **Plan:** `vm0a-plan/2` reserving `canary_exe_sha256`, plus a controller measurement of `/canary` in each case observation.
- **Prefix gate:** at the ownership step, `prefix_gate` returns HOLD and names ownership/2 as the gate, instead of an advisory COLLECT.
- **Receipt:** `vm0a-receipt/2` carrying `authorization_sha256` and `consumption_sha256`, so that `bound.assess` checks the link directly.
- **Ledger:** a durable store adapter behind `verify` and `commit` with a monotonic anchor, which also closes the P4-class rollback gap.
- **Reason codes** for `reasons.py`:

  | Proposed code | Meaning | Codes used now |
  |---|---|---|
  | `ownership.observer_unbound` | observer or channel epoch differs from trusted input | `lifecycle.untrusted_source` |
  | `ownership.challenge_stale` | evidence before the challenge, after the deadline or for another challenge | `lifecycle.out_of_order`, `lifecycle.contradictory` |
  | `ownership.clock_ambiguous` | another boot, missing or equal stamps | `lifecycle.out_of_order` |
  | `ownership.replayed` | challenge, authorization or receipt used again | `lifecycle.duplicate_id` |
  | `ownership.ledger_uncertain` | the journal does not verify against its anchor | `lifecycle.missing_evidence` |
  | `ownership.consumed` | the authorization was already consumed | `lifecycle.duplicate_id`, `bound.collection_unauthorized` |
  | `ownership.copy_ambiguous` | lost response, interruption or partial copy | `lifecycle.collection_transport_error`, `lifecycle.collection_mismatch` |
  | `ownership.copy_unbound` | copy receipt not linked to authorization, consumption or final receipt | `bound.receipt_mismatch` |

## Reviewer's check

```bash
make test && make review
python3 -B -m lab.vm0.offline
PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
PYTHONPATH=.:tests python3 -B reviews/w02/bound_mutations.py
python3 -B -m unittest -v tests.test_vm0_ownership tests.test_vm0_ownership_ledger tests.test_vm0_ownership_appraisal
```

Start with `Exhaustive.test_no_reachable_trace_sends_a_second_request` and `Crashes.test_each_crash_boundary_with_each_storage_fault`. Every path in them has at most one COLLECT.
