# Implementation Plan

> Historical Qwen note for the first receiver increment. Its original scope and counts describe the old checkout. The correct control count is 49. Use [W02](docs/next.md), [the integration review](docs/integration.md) and [the backlog](docs/backlog.md) for current work.

## Overview

Implement the locally verifiable part of the documented next work cycle (backlog 0.6 → 1.6 → 1.2 → 1.8): a trusted receiver with durable queue, watchdog and host gate for task 1.6, runsc version pinning preparation for task 0.6, and fail-closed target-runtime lab scaffolding for tasks 1.2 and 1.8 — all without a runsc binary, which does not exist in this environment.

The repository is a security-first PoC (v0.3.0, Finnish documentation) where every lab run must end in HOLD or STOP_AND_QUARANTINE and documentation tables are a tested interface (56 decisions ↔ 58 tasks ↔ 53 controls, checked by `tests/test_traceability.py`). All 53 existing tests pass on Python 3.14.4 + jsonschema 4.19.2. The next-cycle requirements from README/backlog: separate silent natural EROFS denial from open-never-attempted, external identifying proof per event, and never substitute a missing observation with the program's report.

Approach: additive modules only. `policy/sandbox.json`, `contracts/`, `docs/results/`, `observe/decision.py`, `observe/events.py`, `lab/matrix.py` and `controller/` stay untouched because `POLICY_HASH`, the saved lab sample and the verified 33-run behavior are bound by tests. New code follows existing conventions: small modules, security-posture docstrings, `type(x) is not int` guards, frozen dataclasses, unittest tests, no new dependencies.

## Types

- `QueueStats` (frozen dataclass, `observe/queue.py`): `committed: int`, `bytes_used: int`, `torn_bytes: int` — recovery result of the durable queue.
- `QueueFull`, `SaveFailure` (exceptions, `observe/queue.py`): bounded-queue rejection and durable-write/fsync failure; both become coverage gaps in the receiver (D39).
- `HealthEntry` (frozen dataclass, `observe/receiver.py`): `at_ns`, `channel`, `reason` (subset of the schema's `coverage_gap` reasons: ambiguous, queue_full, save_failure, heartbeat, lost), `record_sha256: str | None`. Receiver-side forensics only; never an audit event.
- `HostGate` state (`observe/receiver.py`): open runs, suspects (open at drain time), `drained` flag, recorded `resolutions` (64-hex operator evidence digests).
- `Watchdog` (`observe/receiver.py`): `budget_ns`, per-channel last-beat map; deterministic `run()` loop with injected clock and stop predicate (external watcher model; production watcher is separate-process work, stays open).
- `TrustedReceiver` (`observe/receiver.py`): owns `Session`, `DurableQueue`, `Watchdog`, `HostGate`, health log, `accepted` count.
- Pin manifest `sensor/gvisor/pinned.json`: `{scope, version, runsc_sha256, release_ref, notes}`; empty `version`/`runsc_sha256` = fail closed until task 0.6 fills them from an approved release publication.
- Preflight record (written to gitignored `out/`): `{runsc_sha256, pinned_version, version_output, runtime_verified: false, metadata_sha256, missing, status, recorded_at}`.
- `lab.gvisor.Blocked` (exception) and the case plan mapping (`{case: {family, proof}}`).

## Files

New:
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/observe/queue.py` — bounded durable line queue (JSON lines, fsync per append, torn-tail recovery).
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/observe/receiver.py` — `Watchdog`, `HostGate`, `TrustedReceiver`, `HealthEntry`.
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/lab/gvisor.py` — target-runtime scaffolding: `requirements()`, `case_plan()`, `launch()` that always refuses (blocked marker).
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/sensor/gvisor/pinned.json` — empty fail-closed pin manifest.
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/tests/test_receiver.py` — 1.6 experiments: peer binding, crash/disk-error/queue-full/watchdog, drain, seal.
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/tests/test_gvisor.py` — pin manifest, version pinning, preflight record, blocked scaffold.
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/implementation_plan.md` — this document.

Modified:
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/tools/runsc_preflight.py` — add `ROOT`, `PINNED`, `load_manifest()`, `run_preflight()`; rewrite `main()` (manifest first, exact `runsc --version` pin check, CLI digest cross-check, record file in `out/`). `inspect()` and `NEED` unchanged.
- `/home/tatu/Code/AI/Sandbox/agent-sandbox-v0.3.0/README.md` — one new bullet (receiver/queue) and one updated bullet (preflight pin + gvisor scaffold) under "Mikä on jo ajettavissa?", in Finnish.

Unchanged (deliberately): `policy/sandbox.json`, `contracts/`, `docs/results/`, `docs/*` tables, `observe/decision.py`, `observe/events.py`, `controller/*`, `gateway/*`, `lab/matrix.py`, `lab/linux.py`, `lab/probe.c`, `sensor/linux.py`, `Makefile`, `requirements.txt`, `.github/`. Backlog task states stay as they are (1.6 remains "Osittain", 0.6 remains "Estynyt") because cluster delivery, peer processes and the trusted binary are still open.

## Functions

New in `observe/queue.py`: `DurableQueue.__init__(path, *, max_entries=4096, max_bytes=8MiB, fail_appends=0)` (bounds validated), `.open()` (creates fd, recovers), `.close()`, context manager, `.recover()` (resync counters, truncate torn/corrupt tail, fsync), `.append(record)` (bounds → `QueueFull`; short-write loop + fsync → `SaveFailure`; injection counter), `.replay()` (committed records in order), `.committed` property.

New in `observe/receiver.py`: `Watchdog.register(channels, now)` (setdefault beats), `.beat(channel, now)`, `.overdue(now)` (sorted tuple), `.run(on_breach, should_stop)` (once per channel); `HostGate.request(run_id)` (refuses when drained or duplicate), `.account(run_id)`, `.drain()` (open runs become suspects), `.suspects()`, `.resolve(evidence)` (64-hex, requires drained and no open/suspect runs); `TrustedReceiver.__init__(binding, channels, queue_path, *, gate, budget_ns, clock, **queue_options)` (notes `lost` on torn tail or `ambiguous` on invalid registration), `.verify_peer(channel, record)` (channel registered, source/epoch match, all binding fields match — D55 binding before normalization), `.ingest(channel, record, now_ns=None)` (verify → durable append → beat → `Session.ingest`; failures note health + `session.gap()` + `gate.drain()`), `.heartbeat_check(now_ns=None)`, `.seal(*, complete=True, verified=False, export_validated=False)` (queue recover; torn tail or committed≠accepted → `lost` note; delegates to `Session.decide`), `.close()`.

New in `tools/runsc_preflight.py`: `load_manifest(path=PINNED)` (object with non-empty `version` and 64-hex `runsc_sha256`, else `ValueError`); `run_preflight(exe, manifest, run, expected_sha=None)` → `(record, failures)`; `run` is a callable `[cmd] → stdout bytes` (injected for tests). Failures in order: CLI-digest conflict with pin, missing binary, untrusted digest, version ≠ pin, metadata `missing` non-empty.

New in `lab/gvisor.py`: `requirements(manifest_path=PINNED, which=shutil.which)` → `(ok, reasons)`; `case_plan()` (six 1.1 cases + `receiver-break` with queue-replay proof + `natural-erofs` with seccheck proof); `launch(*, manifest_path, which)` (raises `Blocked` — never falls back, even when requirements pass, because the seccheck integration of 1.2/1.8 is not written).

Modified: `tools/runsc_preflight.py::main(argv=None)` — manifest load failure exits `BLOCKED: pinned manifest unusable: …`; `--expected-sha256` empty string treated as absent and must not conflict with the pin; record written (with `status`, `recorded_at`) to `out/preflight-<UTC>-<rand>.json` whenever the digest was trusted; exit 0 only when `failures` is empty.

Removed: none.

## Classes

As listed under Types, with paths: `QueueStats`, `QueueFull`, `SaveFailure`, `DurableQueue` (observe/queue.py); `HealthEntry`, `Watchdog`, `HostGate`, `TrustedReceiver` (observe/receiver.py); `Blocked` (lab/gvisor.py). No class inheritance changes; `TrustedReceiver` composes the existing frozen `Session`/`Result` from `observe/decision.py` without modifying it.

## Dependencies

No new packages. Standard library only: `json`, `os`, `hashlib`, `time`, `dataclasses`, `tempfile`, `shutil`, `subprocess`, `re`, `argparse`, `sys`, `pathlib`, `uuid`, `datetime`, `unittest`. `requirements.txt` (jsonschema==4.26.0) unchanged; transitive locking remains future work (README).

## Testing

- `tests/test_receiver.py`: clean seal reaches READY; foreign epoch / wrong channel → `ambiguous` + drain + unqueued; `max_entries` bound → `queue_full` + HOLD + drain_host; injected save failure → `save_failure` + drain; watchdog silence past budget → `heartbeat` + drain; watchdog loop reports each channel once; crash with torn tail → recovery truncates and replays intact records; receiver restart over damaged tail → `lost` + drain; seal detects records lost after mid-stream damage (committed ≠ accepted); duplicate delivery stays idempotent (AS-001 only, no drain); queue bounds/replay/injection unit tests.
- `tests/test_gvisor.py`: preflight pass records full result; version mismatch blocked; untrusted/missing binary returns no record; CLI digest conflict blocked; metadata gap reported; manifest fails closed on empty/invalid values; shipped pin is empty; scaffold requirements fail closed; `launch()` always raises `Blocked`; case plan covers 1.2/1.8 names.
- All 53 existing tests must keep passing (`make test`). `make lab` will be attempted once; AppArmor `apparmor_restrict_unprivileged_userns=1` may block bubblewrap here — a failure is an environment finding, not a code failure, and is reported as such.

## Implementation Order

1. Create `sensor/gvisor/pinned.json` (empty pin), `observe/queue.py`, `observe/receiver.py`.
2. Create `tests/test_receiver.py`; run it.
3. Extend `tools/runsc_preflight.py` (manifest, version pin, record, new `main`); create `lab/gvisor.py`; create `tests/test_gvisor.py`.
4. Update README bullets.
5. Run `make test` (full suite), fix any failures, attempt `make lab`.
6. Summarize results and note what remains open (cluster receiver delivery, true peer processes, runsc binary, seccheck integration, stop-ack measurement in 1.2/1.8).