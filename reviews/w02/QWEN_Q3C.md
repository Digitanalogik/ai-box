# W02 · Qwen Q3c · Can the supervisor observe a worker exit before it lets storage proceed?

Read `AGENTS.md`, `SECURITY.md` and `reviews/w02/INTEGRATION.md` first. Your base is the full tip of `integration/w02-v3-q3b` in the supplied bundle. Match the full ID and the bundle hash to the owner's handoff. This is a fixed, private Linux experiment for 1.7. No changes to the platform, no external traffic, no real agent, model, VM or release. Stop for owner review after this card.

## A. Reproduce the incoming version first

Use a fresh short directory, e.g. `~/q3c`. Keep older results and IDE files intact. The bundle contains the shared branch plus the history used for comparisons. Starting at the clone root, before any changes, record the return code of **each** command and keep the two summaries from this baseline separately.

```sh
git branch --show-current
git status --porcelain
git rev-parse HEAD
git fsck --full --strict
make test
make review
make compare-history
make verify
python3 -B -m unittest -v reviews.w02.test_peer_check reviews.w02.test_probe_check
python3 -B -m reviews.w02.barrier_control
python3 -B -m lab.peer
PYTHONPATH=. python3 -B reviews/w02/peer_check.py out/peer/evidence.json
python3 -B -m lab.peer.stop_probe
```

Run `PYTHONPATH=. python3 -B reviews/w02/probe_check.py "$summary"` with `summary` set to the **exact fresh path** printed by the last command. Hash both summaries immediately. Never pick an old file by glob or overwrite the baseline. Use a second clone for later runs if needed. If a probe is blocked, report its actual status without substituting a previous result.

Expect 583 discovered project tests, the documented P4/N4 review skips, 19 cases plus 10 repeats for `lab.peer`, and 5 × 3 rows for `probe_summary/2`. Check six closures of granted work, six worker declarations and 15 unknown independently verified effects. The previous `/1` claim of nine closures includes three cases with no issued grant. Report any difference. Keep the existing independent checkers frozen. The pipe control has three exits and three live counterexamples. It cannot certify IPC.

If AF_UNIX is blocked, deliver a blocked baseline with the exact failing stage. Do not bypass host restrictions. If an incoming lab defect reproduces on a supported host, isolate it in a regression test and a separate minimal commit within your scope. For any shared or core defect, report it and keep the gate closed.

## B. One small causal experiment

Create `w02/qwen-q3c` at the verified tip. Write only under `lab/peer/`, `tests/test_peer_q3c*.py` and `docs/handoffs/w02/qwen-q3c.md`. Keep `observe/`, frozen tests, approvals, policy, reviews, shared docs and handoffs from previous rounds intact.

1. Add a separate, argument-free `python3 -B -m lab.peer.exit_probe` using fixed inert children in a private directory. Keep Q3b reproducible. Use one supervisor, one receiver and one registered worker with a lifetime-bound handle. If an outstanding write needs a producer waiting for its ACK, make that a separate child. Correlate attempt, epoch, sequence and grant. Allow one grant at most.
2. Hold the receiver at a bounded pre-append barrier. It must notify the supervisor and wait for an explicit continue or cancellation. Use the existing lab wrapper around the actual append for enter/return observations. Preserve the difference between barrier, append, durability and seal. No core callback is needed for this experiment.
3. Close the active grant, deny further requests and address the worker directly. Record barrier receipt, grant closure, stop target and send, worker report receipt, **independently observed exit of that exact child**, permission to proceed, append return, stored/ACK counts and seal separately. Use a retained child handle and verified exit status, with pidfd when available. Compare causal order on the supervisor clock. Omit an unavailable stamp with an explicit reason. A send, a self-report, socket EOF and a receiver exit cannot establish worker exit.
4. Run paired trials with the **same report**. One worker exits cleanly and the other stays alive past the deadline. In the first case, require confirmed exit strictly before permitting the one already pending append. Replay it once. In the second, cancel and confirm zero rows. No release, no second grant. Separate cleanup exits from observations. Use `reviews/w02/barrier_control.py` as a small reference.
5. Exercise a genuine wrong-attempt ACK for a correct request, a missing or late ACK, a contradictory report and critical replay after storage failure. Include one registered peer sending a partial frame on the supported stream path. Keep absolute deadlines and supervisor responsiveness. A wrong observation remains a different case. An uncertain operation never grants new work or counts as measured success.
6. Run each variant at least three times with independently spawned children. Test the evaluator independently with missing, reordered, duplicate, contradictory and type-confused values. Any unexpected cardinality or missing required witness must prevent a pass. No timing percentile, D6, whole-sandbox containment or live-effect claim.

## C. Return

Repeat A in the corrected tree and from a fresh clone of the delivery. Include the new experiment and its separate versioned summary. Report each denominator, control outcome, unique failing tests, skipped checks, exit codes, environment limits, measured gaps and a small before/after table in your handoff. Send only the bundle and reviewed aggregate JSON files with SHA-256 values. No raw channels, real identifiers, absolute paths or unreviewed output directories.

Commit named files only. Run the following in a clean checkout after the last commit. An IDE addition is a reason to use another clean clone. Leave unrelated files untouched.

```sh
(
  set -eu
  ref=refs/heads/w02/qwen-q3c
  test "$(git symbolic-ref HEAD)" = "$ref"
  base="$(git rev-parse refs/remotes/origin/integration/w02-v3-q3b)"
  git merge-base --is-ancestor "$base" HEAD
  test "$base" != "$(git rev-parse HEAD)"
  test -z "$(git status --porcelain)"
  git diff --check "$base"..HEAD
  git diff --name-status "$base"..HEAD
  file="../agent-sandbox-w02-q3c-$(git rev-parse --short=12 HEAD).bundle"
  test ! -e "$file"
  git bundle create "$file" "$ref"
  git bundle verify "$file"
  sha256sum "$file"
)
```

Report the base and tip in full. Leave integration, master, tags and remotes unchanged. No push.
