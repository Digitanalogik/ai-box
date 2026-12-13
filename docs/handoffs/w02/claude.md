# W02 · Claude · VM-0a evidence and lifecycle validation

- **Source:** commit `7f46ec0f0d99bcfc0182f73fbe691be938840302`, taken from the archive comment of `AI-Agent-Sandbox-7f46ec0-Claude.zip` (SHA-256 `69191edcc95e7d1a0b8681a6930c004d47efb4ac93d5a2a6380dfc3349acce51`). The archive held no Git objects, so the work was done in a disposable copy with no new history.
- **Author:** Claude (Opus 5.5).
- **Status:** ready for review, offline only. Stopped before any merge, tag, push or live VM.
- **Scope:** W02 VM-0a only. 22 new files (14 in `lab/vm0/`, 8 `tests/test_vm0_*.py`) plus this note. No existing file changed. Standard library only. Nothing was installed, and no VM, runtime binary, listener, shell wrapper or cleanup command was used. The source facts about sidecar names and session settings come from the pinned gVisor commit `45c1d7d9` in a partial clone already in my workspace. Reading those few source files fetched their blobs from GitHub. No binary was downloaded.

The counterexamples in `reviews/2e5c258` are defects of my own earlier `vm0-kit-20261213.zip`: deletion by name after a failed or uncertain launch, exit 255 read as a successful cut, and analyses that passed on empty, failed or simulated evidence. VM-0a is built so that these paths cannot be expressed. The model has no deletion verb, nothing targets a name after a failure, and every negative result must have one meaning.

## What the candidate does

| Module | Responsibility |
|---|---|
| `lifecycle.validate(attempt, raw_windows, used_names, used_ids)` | Fixed order absent → created → inventory → management → isolation → preflight → idle and erofs cases → collection → preservation. Refuses missing evidence, wrong order, duplicate identifiers, reused names or IDs, untrusted sources and extra fields. Returns the next allowed action as data from `lifecycle.VERBS`, which has no delete, stop, purge or cleanup verb. Ends in `PRESERVE_FOR_REVIEW` even on success. |
| `distribution.compare`, `invocation_allowed` | Approval record against measured manifest: release, commit, arch, archive SHA-512 and, for every member, path, type, mode, size and SHA-256. Requires `runsc`, `gvisor_sentry` and `gvisor-sentry-prewarmer` at their source paths. Rejects missing, extra, duplicate, linked and irregular members. A mirror counts as one origin. A mismatch allows no invocation for any purpose, and cleanup is never a purpose. |
| `startup.check_startup`, `check_negative_control` | Cleared environment, required flags, the exact reviewed session with `ignore_missing` and `ignore_setup_error` off, created state with the controller's ID, registered version, one connection from the approved sentry hash, handshake 1, one `Default` session with one remote sink and zero counters. A negative control is HELD only with its intended cause and proof that nothing started. A warning followed by a running sandbox is a failure. |
| `isolation.check` | Positive v4 and v6 controls before the cut, hypervisor link and forwarding evidence for both families, a healthy and separate management channel afterwards, and ENETUNREACH or EHOSTUNREACH on literal addresses. Exit 255, a missing tool, DNS, TLS and timeouts are not proof. |
| `pair.check_case`, `check_pair` | Decodes private frames with the existing `wire` and `evidence.classify_pair` and adds an independent diagnosis. Binds the controller's runtime ID, source epoch, endpoint and raw-window digest, and the started workload to `/canary` in the planned mode. Requires the actual read-only mount, unchanged before and after hashes, a READY startup and a clean cut that matches the window. An erofs window without the denied open is INCONCLUSIVE, never idle. |
| `cuts.check_cut`, `check_series` | Exactly pause → drain → list → drain → resume on one sandbox, with increasing timestamps. Same session, connection and epoch. No drops, decreases, malformed frames, extra connections or frames after the pause, and new frames in every cut. Completeness stays UNPROVEN. |
| `summary.summarize` | The only exportable result: closed vocabularies, registered reason codes and bounded counts. No IDs, paths, arguments, digests, guest fields or raw bytes. |
| `doubles`, `fixtures`, `before`, `offline` | An in-memory host and launcher double, synthetic builders, the before/after matrix and the no-argument runner. |

Fixed in every result: `runtime_verified=false`, `release_enabled=false`, `advance=false`, `completeness=UNPROVEN`, `recommend_vm1=false` and the label `SIMULATED`. The 11-point raw profile is checked on its own. The project's named ftruncate requirement is reported separately as UNMET.

## Before and after (`python3 -B -m lab.vm0.offline`)

| ID | Counterexample in reviews/2e5c258 | Before | After |
|---|---|---|---|
| H1 | host-mocks mp_collision | rc 1, delete requested | BLOCKED at created; requests LOOKUP_ABSENT, CREATE, PRESERVE; destructive 0 |
| H2 | host-mocks lv_uncertain | rc 1, delete requested | BLOCKED at absent; the other VM is untouched |
| H3–H4 | host-mocks probe255, Multipass and libvirt | run started, declared blocked, delete requested | BLOCKED at isolation (transport error); no case runs, nothing is deleted |
| E1–E3 | empty, failed preflight, simulation | rc 0, "continue with VM-1" | setup and collection recorded separately; hint FIX_SETUP or SIMULATION_ONLY; never VM-1 |
| E4–E5 | missing create result, wrong cause | PASS | INCONCLUSIVE, FAILED |
| E6–E9 | equal drops 7/7, failed drain, async frame, absent rc and session | clean | LOSSY, INVALID, ASYNC, INVALID |
| E10–E14 | orphan enter, invalid row, missing identity, mixed containers, missing close and hash | PASS | INCONCLUSIVE or INVALID with reasons |
| E15–E17 | step 11 without frames; 100 empty or lossy cuts | PASS | EMPTY; series FAILED |
| E18 | argument marker in raw base64 | leaked | summary carries no argument, path, digest or raw byte |
| E19–E20 | only runsc compared; irregular entry | ok | REJECT, no invocation |
| P1–P2 | named ftruncate absent; two release files | — | raw profile MATCH and named UNMET; one trust origin |

All 26 rows pass. The runner prints each row with the exact values from the JSON files.

## Test matrix

| Check and command | Expected | Actual | Environment and limits |
|---|---|---|---|
| `make test` at the source commit | 177 | 177/177 OK | Linux 6.18 x86-64, Python 3.13.18, jsonschema 4.26.0, unprivileged user |
| `make test` with this candidate | 177 + new | **265/265 OK** in about 7 s | Same. The fuzz tests take most of the time. |
| New suites | — | lifecycle 32, distribution 9, startup 9, isolation 7, cuts 10, pair 10, summary 5, before/after 6 (88) | In memory, no subprocess or socket |
| `make review` before and after | review suites unchanged | rc 0 both times. Project tests 177 before, 265 after. Unchanged: 6 work-tree tests and suites of 26, 12, 6 (P4 skipped), 11, 6, 13 (N4 skipped) and 8 | P4 and N4 remain the known limits |
| `python3 -B -m lab.vm0.offline` | 26/26 | 26/26, exit 0 | Synthetic |
| Robustness | no exception, no opened action | 3,524 mutated attempts: none raises; every top-level and targeted nested mutation blocks | Type substitutions at every nesting level |
| Static safety | no side effects | AST check: no process, socket, file-write or delete call in the new modules | The checker has its own positive test |
| Other interpreters | — | The new VM-0a suites (94 incl. the 6 existing offline tests) pass on Python 3.11.18 and 3.12.3. The full project suite fails there on the missing `jsonschema` (13 import errors in existing tests) | Nothing installed; full suite measured on 3.13.18 only |
| `make compare-history` | — | **Not run** | Needs Git objects; the ZIP has none |
| `make verify`, live runs | — | **Not run** | Out of scope for W02 VM-0a |

The required control table in `docs/next/CLAUDE.md` maps to the tests as follows:

- Setup and collection: `test_empty_evidence…`, `test_header_controls` and E1–E5.
- Preservation without any action by name: the `HostFailures` tests and `test_collection_mismatch…`.
- Labelled observations: `test_denial_and_idle…` and `test_missing_final_event…`.
- Fixed workload: `test_workload_must_be_the_planned_canary`.
- Invalid or inconclusive evidence: `test_wrong_container…`, `test_unpaired_enter…` and `test_mount_hashes…`.
- Cuts that are not clean: `test_drops_are_never_clean`, `test_counters…` and `test_hundred_empty_or_lossy_cuts_fail`.
- No promotion and no leakage: `test_guest_claims_are_not_promoted`, `test_markers_in_paths_and_raw_bytes_never_leave` and `test_marker_in_arguments_never_leaves`.

## Residual limits

1. **Everything is synthetic.** Real `trace list`, mountinfo, peer and lookup formats are unmeasured. The first real run must update the parsers in review and must not filter unknown events silently.
2. **Sources are labels.** The model trusts the `host` and `controller` tags. It does not authenticate who produced a record. A reviewed launcher needs bound records.
3. **The approval record is taken as given.** Who approves a release, and how, is outside the model. Nothing here approves a pin.
4. **Peer binding is unverified.** The sink peer is assumed to be the approved `gvisor_sentry`. If the peer cannot be read, the result is INCONCLUSIVE.
5. **A v4-only lab blocks.** Dual-stack positive controls are required. A reviewed form of "family absent" evidence would be a separate decision.
6. **No mount method yet.** A way to read the sandbox's real `/ro` mount without disturbing the observation window is not defined.
7. **Staging is not modelled.** How the approved archive and the canary reach the guest before the cut is left to a reviewed staging step. The canary binary's own hash is not in the approval record yet; only its argument vector is bound.
8. **Completeness is not proven.** A clean cut is local consistency only. There is no source sequence number or final acknowledgement, and D54 and D57 stay open.
9. **One read-only collection is allowed after a failed case,** by immutable ID only. Reviewers may prefer PRESERVE only, which is a one-line change in `lifecycle._plan`.
10. **Bounds are proof-of-concept values** (16 observations, 64 frames, 4096 files), and `--debug` and `--ignore*` are refused at measured startup.
11. **x86-64 only.** arm64 is unsupported by design.

## Change proposals (separate, not applied)

No existing helper needs a code change. `evidence.assessment` and `cut_consistent` stay as they are. `pair.check_case` and `cuts.check_cut` are stricter and are the VM-0a decision path. The proposal below is documentation only, for the shared `lab/vm0/README.md`:

> VM-0a lisää sivuvaikutuksettoman elinkaarimallin (`lifecycle.py`), jakelun, käynnistyksen, eristyksen, havaintoparin ja mittausrajan tarkistukset sekä rajatun yhteenvedon. Aja `python3 -B -m unittest discover -s tests -p 'test_vm0_*.py' -v` ja `python3 -B -m lab.vm0.offline`. Koekortti on tiedostossa CARD.md. Malli ei voi käynnistää, pysäyttää tai poistaa mitään.

**Suggested status:** mark VM-0a complete offline. The first real pair stays blocked until the four inputs in `lab/vm0/CARD.md` exist: a reviewed launcher, an approval record, a mount method and a dual-stack control. 0.6 stays blocked and gate 1 stays closed.

## Reviewer's repeatable check

```bash
python3 -B -m unittest discover -s tests -p 'test_vm0_*.py' -v
python3 -B -m lab.vm0.offline
make test && make review
```

The case that must stay blocked is row H2 of the runner, checked in `tests/test_vm0_before_after.py`, together with `test_preexisting_vm_is_left_alone`. An uncertain lookup next to an existing VM must end with only LOOKUP_ABSENT and PRESERVE, and the other VM must be unchanged.
