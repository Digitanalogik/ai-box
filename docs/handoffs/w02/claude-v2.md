# W02 · Claude · VM-0a v2: controller reservations and sender roles

- **Review snapshot:** archive comment `0e3cae71fb7c875bc7d8f00183b443f8f4f1c305`. The archive is `AI-Agent-Sandbox-W02-VM0a-Claude-v2-0e3cae7.zip`, SHA-256 `25e4e3898f9b8d73cccb704ed60cb4d919c0486ab3df24c765772ce0b6b974a8`. I worked in a fresh copy with no Git history.
- **Author:** Claude (Opus 5.5).
- **Status:** ready for review, offline only. Stopped before any merge, push, VM or rollout.
- **Scope:** 7 new files: `lab/vm0/bound.py`, `lab/vm0/roles.py`, `lab/vm0/VM0A-V2.md`, three test files and this note. No existing file changed. Standard library only. No network access, no Git fetch, no installation, no listener, no host or VM tool.
- **Decision applied:** after any failed case, the next step is an immediate local PRESERVE. The review branch implements this in `lifecycle._plan`, and v2 keeps it. Neither `assess` nor `prefix_gate` ever proposes a collection after a failure.

The review found three faults in my v1:
- it collected after an untrusted case result (10 COLLECT and 15 PRESERVE requests in a combined fault);
- it used a 64 KiB metadata limit, while the release prints about 203 KB;
- it accepted nine coherent substitutions locally.

The review branch fixed the first two. v2 addresses the third with independent binding.

## What was added

| API | What it does |
|---|---|
| `bound.assess(attempt, raw_windows, plan, receipt)` | Final verifier. Reuses `lifecycle.validate`, then binds the following to the plan: attempt ID, name and nonce; allocated VM ID and host key in every observation that names them; the approval digest; the target digest before and after both cases; and every case field, including the startup state, listener and cut IDs. The private windows, with their frame and byte counts, are bound to the receipt and the reserved references. Extra or missing windows are rejected, and so is any receipt that is not bound to this plan's digest. Integers are compared strictly with `same()`, so `True` is never 1. Inputs are not modified. The result has the lifecycle shape: a mismatch is BLOCKED with `pair` other than MATCHED, `preserved=false`, `next_actions=[PRESERVE]` without a guest target, and hint FIX_SETUP or FIX_COLLECTION. If a contradicted fact precedes a collection, the result also gets `unsafe_transition`: no retroactive authorization. |
| `bound.prefix_gate(attempt, raw_windows, reservation, allocation, captures=, pending=, ownership=)` | Time-ordered model of the controller: reservation at T0, allocation at T1 right after CREATE, a capture receipt per finished case at T2, and a fresh ownership check at T3 before the single COLLECT. A failed or mismatched preflight leaves no runtime purpose. A start that is not READY against the reservation blocks the case. Pre-start purposes are only `create`, `list` and `state`. |
| `roles.check_prestart`, `check_poststart`, `from_legacy_peer`, `summarize` | Connector (approved runsc), declared transfer and event producer (approved sentry), each identified by boot ID, PID and start ticks plus UID and digest, as observed by the controller. Pre-start and post-start results are separate, and the data frame must follow the workload start. The pre-start record is verified again rather than trusted. The legacy single-peer record is always INCONCLUSIVE. This experiment is separate from `bound.py`; neither imports the other. |

`VM0A-V2.md` is the operator-card correction. Its eight topics are staged checks, executable versus target digests, local preservation, fixed endpoints on both sides of the cut, non-forwarding management, plan and observer authentication, measuring the process chain, and timeouts versus absence.

## Results, before and after

| Command | Baseline 0e3cae7 | With v2 | Note |
|---|---|---|---|
| `make test` | 282 OK | **331 OK** | +49: bound 19, prefix 17, roles 13 |
| `make review` | rc 0 | rc 0 | Project suite 282 → 331; the rest unchanged: 6 work-tree tests and suites of 26, 12, 6 (P4 skipped), 11, 6, 13 (N4 skipped) and 8 |
| `python3 -B -m lab.vm0.offline` | 26/26 | 26/26 | — |
| `reviews/w02-vm0a/vm0a_review.py` | 9 substitutions accepted locally | 9, unchanged | Local-only validation still cannot see them, as expected |
| `reviews/w02-vm0a/bound_checks.py` | exit 2, `V2_NOT_IMPLEMENTED` | **exit 0: 19 cases, failed []** | 2 matches pass, 17 are blocked |
| `reviews/w02-vm0a/count_mutations.py` | — | 3,524: 3,504 BLOCKED, 20 INCOMPLETE | Same as `review_changes` in results.json; only PRESERVE is offered |
| VM-0a suites on Python 3.12.3 and 3.11.18 | — | 160 OK on each; the gate passes | The full suite there lacks `jsonschema`, which I did not install |

Platform: Linux 6.18 x86-64 and Python 3.13.18 with jsonschema 4.26.0, run as an unprivileged user.

**Not run:**
- `make compare-history`: the ZIP has no Git objects.
- `make verify` and the receiver lab: not requested in this card.
- Nothing live.

## The 19-case gate

| Case | Result | Hint | Reasons |
|---|---|---|---|
| matched, another_matching_reservation | COMPLETE_PENDING_REVIEW | SIMULATION_ONLY | — |
| no_plan | BLOCKED | FIX_SETUP | missing_evidence |
| no_receipt | BLOCKED | FIX_COLLECTION | missing_evidence |
| changed_attempt | BLOCKED | FIX_SETUP | contradictory, unsafe_transition |
| changed_guest | BLOCKED | FIX_SETUP | id_changed, unsafe_transition |
| changed_runtime, changed_window | BLOCKED | FIX_COLLECTION | contradictory, raw_window_mismatch, unsafe_transition |
| changed_epoch, changed_endpoint | BLOCKED | FIX_COLLECTION | contradictory, unsafe_transition |
| changed_target | BLOCKED | FIX_COLLECTION | different_target, unsafe_transition |
| changed_approval | BLOCKED | FIX_SETUP | preflight_failed, contradictory, unsafe_transition |
| changed_collection | BLOCKED | FIX_COLLECTION | collection_mismatch |
| missing_window, wrong_file_count | BLOCKED | FIX_COLLECTION | missing_evidence |
| wrong_hash | BLOCKED | FIX_COLLECTION | raw_window_mismatch, unsafe_transition |
| wrong_plan | BLOCKED | FIX_COLLECTION | contradictory, unsafe_transition |
| extra_window | BLOCKED | FIX_COLLECTION | raw_window_mismatch |
| missing_preserved_observation | BLOCKED | FIX_COLLECTION | preservation_incomplete |

`unsafe_transition` is reserved for facts that contradict the plan before the collection. Absent or malformed evidence alone does not get it.

## Independent tests (49)

- **`test_vm0_bound.py` (19):**
  - the two matches;
  - every reserved fact and every case field;
  - shapes and distinct identities;
  - strict integers;
  - window and collection receipts;
  - extra, missing and malformed windows;
  - cross-attempt replay, including swapped windows;
  - local failures;
  - no aliasing of inputs;
  - markers in paths, environment and guest reports that stay out of summaries;
  - 228 plan and receipt mutations, all BLOCKED;
  - a static check that neither module has side effects or imports the other.
- **`test_vm0_bound_prefix.py` (17):**
  - every prefix of the happy path;
  - reservation first;
  - allocation before anything after CREATE;
  - preflight failures leave no purpose, including after a failed preflight observation;
  - an unverified or mismatched start;
  - expectations taken from the reservation;
  - capture receipts;
  - missing, stale and foreign ownership;
  - no collection without a matched pair;
  - replay;
  - more than 200 odd-value inputs;
  - no raw bytes in gate output.
- **`test_vm0_roles.py` (13):**
  - only the declared transfer attributes the producer;
  - rejected: a connector alone, a wrong sender with the same UID, a reused PID from another lifetime or boot, an unbound handoff in six variants, a missing sender, events before the start, a self-report or a record from another sandbox or boot, and a runsc digest in the sentry role or the reverse;
  - the legacy peer;
  - odd values;
  - summaries without identities.

## Remaining limits

1. Everything is synthetic. No process chain, socket credential, capture or collection was measured. `roles.py` models what a future controller would observe, and its records claim no live verification.
2. The v1 plan and receipt shapes carry no signature, observer identity, canary executable digest or ownership-check record. `assess` therefore cannot see whether the fresh ownership check happened; only `prefix_gate` requires it. The ownership record shape is my proposal.
3. Labels are borrowed. The adapter uses existing general labels; the specific `bound.*` and `roles.*` labels listed in `VM0A-V2.md` are proposed for review.
4. Not modelled: staging of the distribution and canary, a second isolation check before collection, a trusted clock, and frame completeness. Completeness stays UNPROVEN.
5. The nine substitutions are still accepted by local validation alone, by design. Only the bound path with an independent plan and receipt rejects them.
6. Real formats are unmeasured: `trace list`, mountinfo, `/proc` lifetimes and per-message credentials in the guest.
7. The role model relies on the pinned release shipping `runsc` and `gvisor-bin/gvisor_sentry` as separate members with different digests. A release with one binary for both roles needs another role signal, such as the measured parent chain.

## Reviewer's check

```bash
make test && make review
python3 -B -m lab.vm0.offline
PYTHONPATH=. python3 -B reviews/w02-vm0a/vm0a_review.py
PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
python3 -B -m unittest -v tests.test_vm0_bound tests.test_vm0_bound_prefix tests.test_vm0_roles
```

The case that must stay blocked is the coherent substitute in `test_mixed_inputs_without_retroactive_authorization`. Its epoch changes everywhere, so local validation passes. It must end BLOCKED with `contradictory` and `unsafe_transition`, with no preservation acknowledgement and no guest request.
