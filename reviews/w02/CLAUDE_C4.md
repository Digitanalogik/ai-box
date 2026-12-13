# W02 · Claude C4 · Measure an inert distribution before comparing it

Read `AGENTS.md`, `SECURITY.md` and `reviews/w02/INTEGRATION.md`. Start from the owner's full source ZIP for `integration/w02-v3-q3b`. Verify its SHA-256 and full commit in the archive comment against the handoff. Unpack into a new private folder, enter the project root and preserve a separate untouched copy for comparison. Work offline. No Git initialization, installs, downloads, network, VM, pin changes, execution of candidate files or invocation of preflight.

## Deliver one missing input to 0.6

`lab/vm0/distribution.py` compares an approval with a supplied manifest. Today the caller supplies both. Build an offline measurement adapter for **inert test data**. Keep the existing comparator and ownership model unchanged.

Write new files only in these paths.

- `lab/vm0/measurement.py`
- `tests/test_vm0_measurement*.py`
- `docs/handoffs/w02/claude-c4.md`

Use only private temporary fixture directories you create in tests. No general file-scanning command, archive extraction, environment lookup or operational launcher. Synthetic file contents must be harmless fixed data. No executable invocation even in the matching case.

1. Accept a pre-opened fixture directory and bounded inputs for an inert archive and an inert canary. Start with an independently fixed expected approval. Prove that changing bytes while leaving that approval intact changes the measurement or blocks the case. Never construct the expected values from the same observation under test.
2. Enumerate the entire declared tree independently. Include `runsc`, `gvisor-bin/gvisor_sentry`, `gvisor-bin/gvisor-sentry-prewarmer` and all other approved members. Reject unapproved entries, duplicate or unsafe relative paths, unexpected directories, missing members, non-regular files, multiple links, ambiguous identity and untrusted overrides. Use descriptor-relative opens and no link traversal. Fail closed on missing platform capabilities. Keep access confined to the fixture root.
3. Bound entry count, nesting, individual and total bytes, read iterations and memory before trusting sizes. Derive mode, type, link count, size and SHA-256 from the opened file and streamed bytes. Recheck descriptor and parent-entry identity and relevant metadata before and after reads. Detect incomplete reads, growth, substitutions, inaccessible members and scan errors. State precisely which races a non-atomic walk cannot exclude.
4. Measure SHA-512 of the separate inert archive, SHA-256 of the fixed canary and the target identity separately. Keep policy labels and trusted inputs distinct from measured bytes. Supply only a complete manifest to `distribution.compare`. A matching synthetic comparison is local evidence only. Keep invocation, runtime verification, advancement and release disabled. Do not copy fixture authority into any shared schema or real pin. Document the unproven correspondence between an archive, its extracted tree and the future files in use.
5. Include deterministic tests for a match, every missing role, same-size mutation, extra file, wrong mode, alias, interrupted read, oversized input, directory replacement, changed canary and archive mismatch. Inject faults inside temporary fixtures. Report only fixed labels, counts and inert fixture digests. No real filesystem names in summaries.

## Checks and return

Run from the project root before and after the additions.

```sh
python3 -B -m unittest discover -s tests -p 'test_vm0_*.py' -v
python3 -B -m lab.vm0.offline
PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
PYTHONPATH=.:tests python3 -B reviews/w02/bound_mutations.py
```

Incoming baseline is 237 VM tests, 26 offline corrections, 19 binding checks and 3,524 blocked mutations. Record Python version, return codes, total and added tests. The Linux peer suite runs on the other track. Full-repository results are optional if already supported. Do not weaken tests to satisfy the environment.

Return an additive ZIP with only the new repo-relative paths and `SHA256SUMS` covering them. Its comment must contain the full base commit. Check it on another fresh extraction and compare all incoming files byte-for-byte. Report the package hash, remaining risks and smallest next experiment. Stop here for review. No live startup approval follows from C4.
