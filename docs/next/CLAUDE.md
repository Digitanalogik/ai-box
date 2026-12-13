# W02 · Claude · VM-0a evidence and lifecycle validation

**Goal** — demonstrate that an uncertain VM lifecycle, an unverified runtime or missing observations cannot turn into a successful measurement. The first delivery is entirely offline. Qwen owns a separate local process experiment. You do not need his branch.

## Inputs and boundaries

Use the supplied unified source snapshot. Verify the archive comment or Git HEAD against the supplied full commit. Read AGENTS.md, SECURITY.md, docs/integration.md, lab/vm0/README.md, reviews/2e5c258/README.md and the JSON results in that directory. The old VM-0 kit is historical. Keep it out of the project and never run its wrappers or copy their setup or cleanup paths. The original C1 card describes research questions. Current W02 instructions take precedence.

Work in a disposable copy. If given a complete clone, start `w02/claude-vm0` at the designated clean master. A ZIP needs no new Git history. Add files only under `lab/vm0/`, `tests/test_vm0_*.py` and `docs/handoffs/w02/claude.md`. Preserve existing files, including the independent tests and the locked runtime profile. If an existing helper needs a change, return a separate proposal and a minimal test. Keep the primary candidate additive. Use the Python standard library and local synthetic inputs.

No VM, guest image, binary downloads, installation, real runsc execution, network or host management commands. No shell wrappers, setup, global state, sudo, cluster, live listeners, cleanup commands, remote calls or extraction of guest archives. Model operations as data with tests using in-memory fakes. Never approve a pin, alter policy or generate a trusted audit event. Target the first Linux x86-64 case. Leave other platforms unsupported.

## Deliverables in priority order

1. **A pure lifecycle validator and regression tests.** Consume bounded synthetic observations of an attempt. Model an absent resource, verified creation, immutable ID and owned disk inventory, management health, isolation, preflight, monitored startup, two fixed cases, collection and preservation. Refuse missing evidence, out-of-order transitions, duplicate identifiers and name reuse. A failed launch, unknown lookup, pre-existing VM or changed owner produces zero destructive actions. Preserve every partial result. Even successful collection ends in preservation for operator review. Include no deletion facility.
2. **Distribution and startup checks.** Compare an externally supplied synthetic approval record against a measured manifest. Bind release reference, architecture, digest, member path, type, permissions, sizes and hash for every expected component including the sentry and prewarmer as applicable. Reject missing, extra, duplicate, linked and irregular entries. A mirror of one publisher is one trust origin. No executable invocation on mismatch, even on cleanup. Keep CLI metadata, real distribution verification and startup behavior distinct. Test expected listener, exact session, sink, startup status, registered version and initial counters. A failing negative control needs the intended failure cause and evidence that no workload started. A missing point that merely caused a warning is not a successful control.
3. **Isolation and evidence.** Require positive connectivity control before the planned cut, a separate healthy management channel afterwards, host-side interface and route evidence for both address families and an unambiguous negative result. A transport exit 255, missing tool, DNS error or TLS error alone is insufficient. Verify the actual read-only mount and before/after hashes. Bind a matched idle and EROFS pair with distinct attempt identifiers, controller-supplied runtime IDs, source epochs and raw window references. Use the fixed read-open and close markers around the tested interval. Validate the pause, list, drain and resume results, same session and connection, action ordering, cumulative counts and invalid frame history. Detect asynchronous events between drains. Keep a denial observation separate from evidence of completeness. A missing final event can look like idle.
4. **A safe summary and one-page future experiment card.** Provide a runnable offline test command. Show how a future reviewed launcher would collect a single pair, what would block it and which measurements would discriminate setup failure from a repeatable runtime limitation. Use the input files in reviews/2e5c258 as the before evidence. Test the redacted summary with synthetic markers in arguments, paths and raw bytes. Only allowlisted bounded aggregates may leave the experiment. Keep unrestricted raw data private.

## Required controls

| Synthetic input | Required output |
|---|---|
| Missing setup, empty evidence, failed metadata, mock dataset or wrong failure cause | Never recommend VM-1. Record setup and collection separately. |
| Launch collision, failed lookup, interrupted creation, collection mismatch or transport error | Preserve and block unsafe transitions. No action by name. |
| Valid bracketed denial and idle controls | Distinguish EROFS_OBSERVED and IDLE_PATTERN_ONLY with an explicit simulation label. Never infer absence of an attempt. |
| Wrong container or thread, unpaired enter, invalid row, missing marker, inconsistent return, changed mount or missing source identity | Inconclusive or invalid, with a reason. |
| Positive drops equal on both sides, failed drain, last drop, extra connection, counter decrease, malformed frame or zero frames | Cannot count as a clean cut. A series of 100 empty or lossy cuts also fails. |
| Trusted-looking fields or raw secrets supplied by a guest | No promotion or leakage. Missing, unknown and contradictory states stay blocked. |

Even a perfect simulation must report runtime_verified=false, release_enabled=false, advance=false and completeness=UNPROVEN. Keep the small raw profile separate from the named ftruncate requirement. Do not claim a tested ftruncate operation, independent final acknowledgement, a real STOP, a closed D54 or an approved D57. Defer the real 10+10+10 matrix, induced loss and 100-cut load series.

## Return to Tatu

Run baseline and final `make test` (177 baseline) and `make review` if supported on the disposable Linux copy. Run `make compare-history` only with a full Git checkout. Report real outcomes, skipped cases, platform and reasons. Return a versioned ZIP of **new files only** preserving repo-relative paths, a SHA-256 manifest and a short before/after matrix, or a verified single-branch bundle when working with Git. Identify the exact source commit. Include a bounded operator card and any separate change proposal. Stop before merging, tagging, pushing or trying a live VM.
