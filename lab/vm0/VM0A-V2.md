# VM-0a v2 · operator card correction

Review update for the integrated branch. The eleven diagnostic labels are accepted. FRESH remains a synthetic order check. See the [v3 decision](../../reviews/w02/CLAUDE_NEXT.md) for the next receipt model.

**Status 13.12.2026, review snapshot `0e3cae71fb7c875bc7d8f00183b443f8f4f1c305`: offline model only.** This page corrects `CARD.md` for any future experiment. No launcher, capture adapter or observer exists. All five offline invariants stay unchanged: `runtime_verified`, `release_enabled`, `advance` and `recommend_vm1` are false, and `completeness` is UNPROVEN. Raw windows remain private. Only `summary.summarize` and `roles.summarize` output may leave.

## Staged checks

| Time | Record and owner | Check before going on (`bound.prefix_gate`) |
|---|---|---|
| T0 | Reservation by the controller: attempt ID, nonce, name, approval and target digests, and per case the case ID, runtime ID, epoch, endpoint and window reference | No request at all without it. It holds no VM ID or host key. |
| T1 | Allocation by the controller right after CREATE: VM ID and host key | Nothing after CREATE until it is recorded and matches. |
| Preflight | Approval and manifest comparison, a data operation | Only `version` and `metadata` may run, and only after a match with the reserved approval digest. A failure leaves no runtime purpose, cleanup included. |
| Case | Startup evidence checked against the reservation, never against the observation | `start` only when READY. Otherwise PRESERVE. |
| T2 | Capture receipt from the capture adapter, hashed after capture | The next step needs the receipt to equal the private frames and the reserved reference. |
| T3 | Fresh ownership check after the second case | COLLECT only with a matched local pair, bound cases and a fresh, matching check. |
| T4–T5 | Collection receipt, then `bound.assess` | Final binding only. It never authorizes anything, also not retroactively. |

Any failed, malformed, missing, uncertain or out-of-order step ends the attempt with a local PRESERVE and no further guest request.

## Corrections to the operator card

- **Two different digests.** The canary *executable* (`/canary` in the root filesystem) and the read-only *target* (`/ro/canary`) are different files. `target_sha256` binds only the target, before and after each case. The executable needs its own approved digest in the reservation, plus a measured root filesystem manifest. The v1 plan has no such field.
- **Safe local preservation.** After a failure, keep the received observations, the gaps and the private windows on the controller side, in write-once storage. A preservation receipt lists every observation digest. Nothing is fetched from the guest, nothing is deleted, and the VM and its disks stay as they are until an operator decides.
- **Fixed endpoints on both sides of the cut.** Reserve before the cut: the management address, MAC and pinned host key, the literal probe targets for both address families, and the per-case sink endpoints. After the cut the same management endpoint must answer with the same key. A different endpoint is a different channel, not proof of health.
- **Non-forwarding management.** The management network carries no NAT, no forwarding and no DNS, in both families. Record host-side evidence that management cannot become an egress path. The guest's default route never uses it.
- **Authenticate the plan and the observer.** The reservation and allocation must be authenticated by the controller with a key the guest cannot reach, and stored before the first request. Window and collection receipts must be authenticated by the capture adapter. The fixtures here are deterministic and are not an authentication recipe.
- **Measure the real process chain.** For the connector, record the `SO_PEERCRED` peer when the connection is accepted. For the sandbox, follow the prewarmer → sentry chain, the `/proc/<pid>/exe` digests from the approved distribution, the parent relation and the lifetime triple of boot ID, PID and start ticks. For the descriptor handoff, match the socket inode in the sandbox process with the accepted connection. For each message, record the sender credentials. `roles.py` models the three roles and the order: the data frame comes only after the workload starts. The single-peer startup record stays test data.
- **Timeouts are not absence.** A timeout, an empty read or a missing reply is reported as such, with its bound, and blocks. Only positive evidence counts: a definitive not-found code, ENETUNREACH or EHOSTUNREACH on a literal address, or both markers around the window. Silence never means no event and never means isolated.

## Remaining gaps (not expanded here)

- **Shapes.** The v1 plan and receipt have no executable digest, no observer identity, no signature and no ownership-check field. As a result, `assess` cannot see whether the fresh ownership check happened; the prefix model requires it.
- **Proposed reason labels.** `bound.plan_missing`, `bound.plan_mismatch`, `bound.receipt_mismatch`, `bound.window_unbound`, `bound.collection_unauthorized`, `roles.connector_only`, `roles.sender_mismatch`, `roles.pid_reused`, `roles.transfer_unbound`, `roles.sender_missing` and `roles.data_before_start`. Until a review accepts them, existing general labels are used.
- **No staging step.** The model has no staging step and does not check isolation again before collection.
- **No completeness proof.** There is no source sequence number or final acknowledgement, so completeness stays UNPROVEN. Time is the observation order; there is no trusted clock.
