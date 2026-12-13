# W02 · Claude · VM-0a v3 · one read-only copy

Use the reviewed source snapshot with its full commit in the archive comment. Verify the SHA-256 supplied separately. This card supersedes earlier task scopes for this follow-up. Read AGENTS.md, SECURITY.md, lab/vm0/VM0A-V2.md, tests/test_vm0_v2_review.py and lab/vm0/{bound,roles,reasons}.py. Use a disposable copy. No Git init.

## Decisions from review

The eleven fixed bound.* and roles.* codes are accepted for offline diagnostics. Keep the existing vocabulary and compatibility. An old single-peer record stays inconclusive. Keep connector, descriptor transfer and actual sender distinct. Model pre-start and post-start observations separately.

The five fields of vm0a-ownership/1 can check order in a fixture. They cannot authorize collection. COLLECT from prefix_gate is advisory only. A complete, independently reserved, matched pair may reach a single simulated collection. Earlier failure, unknown ownership, missing isolation or ambiguous partial copy allows local PRESERVE only, without a remote target. Never infer that preservation succeeded. No deletion, retries, release or runtime approval.

## One bounded task

Add only lab/vm0/ownership.py, tests/test_vm0_ownership*.py and docs/handoffs/w02/claude-v3.md. Design a pure Python state transition for vm0a-ownership/2 and a typed receipt using the existing plan, prefix check and pair evidence. Use the standard library, test doubles and fixed data only. Do not edit v2 or the shared files. Document any minimal future integration change separately.

1. Recompute the validated prefix and plan digest. Bind attempt, immutable allocation and VM identifiers, owner nonce, host key, measured approval, target, separate canary executable hash, ordered pair identities, private window digests and capture receipt. Reject unknown, duplicate or wrong-typed fields. Pin the last sequence and the digest of the evidence seen so far. Avoid references to a future receipt.
2. Model an independent controller issuing a fresh single-use challenge after the second capture. Bind the observer and channel epoch via separate trusted test inputs. Bind boot ID, monotonic start, short hard deadline, a fresh read of ownership and a second independent isolation and management check completed after that challenge. Missing observer, changed owner, stale evidence, replay, swapped case, mismatched digest, clock ambiguity and evidence before both captures all block.
3. Model an atomic check-and-consume in a controller-owned ledger before one read request by immutable ID. A lost response, interrupted copy, concurrent duplicate or restart with uncertain ledger must never permit a second request. Include authorization and consumption digests in the copy receipt, then check it again on final appraisal. Do not use a payload boolean as an authentication or persistence oracle. State exactly what the fake cannot prove.
4. Positive control for one simulated copy followed by preservation and an independent negative matrix including truncation, duplicate use, crash boundaries and cross-attempt swaps. Keep external summaries free of IDs, raw content, paths and free text. Runtime verification, actual collection, release and advance remain false. Completeness stays UNPROVEN.

No host or guest actions, VM, shell launcher, live listener, download, network, install, pin, fabricated crypto, policy change or trusted audit insertion. Do not run any historical wrappers.

## Acceptance

Run make test and make review before and after (baseline 340 tests plus the existing review suites). Run python3 -B -m lab.vm0.offline and both commands below. Expect 26/26, 19/19 and 3524 blocked. Explain any missing prerequisite. Git history comparison belongs to the reviewer.

```sh
PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
PYTHONPATH=.:tests python3 -B reviews/w02/bound_mutations.py
```

Return an additive ZIP with only the allowed new regular files at repository paths plus SHA256SUMS, archive comment containing the input commit, outer digest, proof of no overwrites, result table, limits and a one-paragraph integration recommendation. Stop for review.
