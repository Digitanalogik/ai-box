# Implementation Plan

## [Overview]

**Goal:** Replace the unmeasured documentation claim "IPv4/IPv6 routes in `<1 ms`" (`docs/architecture.md:12`) with a measured, scope-defined number, backed by tests that actually verify the attestation mechanism can complete in under one millisecond.

The claim originated in documentation commits (`9e45553`, `a8e8614`, `4abbaaa`) and has never been measured: `orchestrator/attest.py` contains no timing code, and the benchmark/scorecard pipeline records only the boolean `attestation_ok`. This slice adds (1) Tier-1 median-based timing tests encoding the claim directly, (2) an unmocked measurement tool producing operator-pasteable numbers, (3) a `docs/results/` log with real measured evidence, and (4) a scoped, measured rewrite of the architecture doc line. No changes to `orchestrator/`, `benchmark/`, schemas, frozen paths, or Finnish docs/SVGs (owner decision: Option A).

**Scope definition (the crux of honesty, per I10):**
- **S-A (in scope):** `attest.attest_snapshot(snapshot, spec)` — verdict computation over in-memory evidence. Measured p50 ≈ 25 µs.
- **S-B (in scope, what the doc describes):** `attest.attest_pid(pid, spec)` — full external evidence acquisition (pinned procfs reads, `/proc/<pid>/root` mode resolution, PID-stability re-check) + verdict. Measured p50 ≈ 230 µs.
- **Excluded (must be stated in docs):** `_ensure_frozen` (`docker pause` + `inspect` subprocess), the `proc_plus_docker_inspect` fallback (`docker inspect` subprocess, `docker_driver.py:1040–1059`), container startup, key issuance.
- **Assertion policy:** p50 (median) < 1.0 ms — robust to the single-sample GC/scheduler outliers observed (max 3.2 ms). Explicitly *not* a p99/SLA claim (consistent with archived Phase-0 discipline: "Ei p99- tai palvelutasoväitettä").

**Baseline facts:** branch `feat/sub-millisecond` clean at `addd3f5` (= `origin/master`); `make check` green: 564 tests, 5.135 s (already over the 5 s LR-01 target — new tests must add < 100 ms); Python 3.14.4, Linux 7.0.0-48-generic, 32 cores; cross-test-module imports are an established convention (`tests/test_p1_live_runner.py:30` imports from `tests.test_orchestrator_driver`).

## [Types]

No type-system changes. No product dataclasses touched (`RunResult`, `AttestationResult`, scorecard schema all unchanged). Test/tool-local structures only:
- Samples: `list[int]` of `time.perf_counter_ns()` deltas (nanoseconds).
- Percentile helper returns `tuple[float, float, float]` = (p50 µs, p95 µs, max µs).
- Tool emits exit code `0` when both scopes pass p50 < 1000 µs, else `1` (machine-readable for the results log).

## [Files]

### New files
1. **`tests/test_attest_latency.py`** (~70 LOC) — Tier-1 timing tests under `make check`; reuses `GOOD`/`SPEC` fixtures from `tests/test_orchestrator_attest.py` (module-level constants, lines 12/20).
2. **`tools/attest_latency.py`** (~90 LOC) — unmocked measurement tool (`python3 -B -m tools.attest_latency`), stdlib-only, prints percentile table + host context line, exit code encodes the claim check.
3. **`docs/results/attest-latency-2026-12-16.md`** (~40 LOC) — evidence log: claim under test, scope definition (S-A/S-B in; freeze/fallback/startup out), environment, exact commands, measured p50/p95/max table from a real tool run, honest-claims block (`runtime_verified=false`, no p99/SLA claim, Tier-1 workstation measurement, not the VM), follow-ups.

### Modified files
4. **`docs/architecture.md`** (line 12 only, ~2 lines) — replace "and IPv4/IPv6 routes in `<1 ms`" with measured, scope-limited wording, mirroring the measured/unmeasured discipline already used at line 31 for the barrier.
5. **`docs/README.md`** (§1 ACTIVE table, +1 row) — route the new results log, keeping the doc map honest (Tier-1 `test_traceability.py` checks recursive doc links, so the link must resolve).

### Not changed (explicitly)
- `orchestrator/attest.py`, `orchestrator/docker_driver.py`, `benchmark/*`, `contracts/`, `policy/` — zero product/schema diff (Option A).
- `docs/fi/ESITTELY.md:25`, `docs/fi/KAAVIOT.md:29`, `docs/images/04-ylatason-arkkitehtuuri-fi.svg:40`, `docs/images/05-kerroseristys-ja-eteneminen-fi.svg:24` — still carry the bare `<1 ms` claim; recorded as follow-up in the results log (fi docs are humans-only per `docs/README.md`; owner deferred).
- `out/infomercial-pack/` no longer exists in the tree (only `out/AI-Agent-Sandbox-roadmap.html`) — no action.
- All frozen paths untouched.

### Configuration updates
None. `requirements.txt` unchanged (stdlib only: `time`, `statistics`, `os`, `unittest`, `argparse`, `platform`).

## [Functions]

### New — `tests/test_attest_latency.py`
- `_percentiles(samples_ns: list[int]) -> tuple[float, float, float]` — sorted-index p95 + `statistics.median`, converted to µs.
- `class AttestLatency(unittest.TestCase)` with:
  - `_time(self, call, repeats: int) -> tuple[float, float, float]` — per-call `time.perf_counter_ns()` bracketing (same pattern as `tests/test_observe_wal.py:51–56`).
  - `test_snapshot_check_is_sub_millisecond(self)` — S-A: 1 warmup + 600 timed `attest_snapshot(GOOD, SPEC)` calls (~15 ms total); `assertLess(p50, CLAIM_US)` with `CLAIM_US = 1000.0` named module constant citing the claim source (`docs/architecture.md` invariant 2). Failure message includes p50/p95/max.
  - `test_live_pid_evidence_path_is_sub_millisecond(self)` — S-B: 1 warmup + 150 timed `attest_pid(os.getpid(), SPEC)` calls (~35 ms total). Comment records that the verdict on a host PID is legitimately `False` (spec mismatch) while the *full mechanism* — all three checks, SHA-256, PID re-verification, pinned reads — still executes, so the timing is honest.
- Flakiness policy comment: median-based by design; observed single-sample outliers up to ~3.2 ms are tolerated; budget < 100 ms so `make check` stays at baseline.

### New — `tools/attest_latency.py`
- `main(argv=None) -> int` — args: `--repeats N` (default 1000; S-A uses `3*N`), `--pid` (default `os.getpid()`).
- `_time_scope(call, repeats) -> tuple[float, float, float]` — same bracketing helper.
- Output: one host-context line (Python, kernel, `os.cpu_count()`), then a table `scope | repeats | p50_us | p95_us | max_us` for S-A and S-B, then `claim p50 < 1000 us: PASS/FAIL`; exit 0/1. No file writes (numbers are pasted into the results log, following the `vm-rehearsal-2026-12-15.md` operator pattern).
- `if __name__ == "__main__": raise SystemExit(main())` — matches `tools/runsc_preflight.py` conventions (`def main(argv=None)`, `argparse.ArgumentParser(description=__doc__)`).

### Removed functions
None. No product function signatures change.

## [Classes]

- New: `AttestLatency(unittest.TestCase)` in `tests/test_attest_latency.py` (repo uses `unittest`, not pytest).
- Modified/removed classes: none.

## [Dependencies]

None. No new packages; `requirements.txt` (`jsonschema==4.26.0`) untouched; tool is stdlib-only.

## [Testing]

- **Tier-1 (`make check`):** the two new tests run automatically; expected suite size 564 → 566, added wall time < 100 ms. Watch LR-01 (baseline already 5.135 s).
- **Unmocked proof (AGENTS.md §4 #5):** `python3 -B -m tools.attest_latency` executed for real on this workstation; raw output pasted into `docs/results/attest-latency-2026-12-16.md` with commands, environment, and limitations (Tier-1 workstation, not the dark VM; verdict-False host PID for S-B; no p99/SLA claim; `runtime_verified=false`). Re-running inside the Tier-3 VM is an optional follow-up, not a gate for this slice.
- **Existing tests:** no modifications; `test_traceability.py` / recursive doc-link checks validate the new `docs/README.md` row and `architecture.md` → results-log link.
- **Handoff gates:** `make check` green; `git diff --stat` reviewed (net ≈ 200 LOC, all tests/docs/tool — zero product LOC); `git diff --cached --check`; explicit `git add -- <named paths>`; commit prefix `[sub-millisecond]`; structured handoff per `.agents/skills/slice-handoff/SKILL.md`.

## [Implementation Order]

1. Save this document as `implementation_plan.md` (repo root).
2. Create `tests/test_attest_latency.py`; run `python3 -B -m unittest tests.test_attest_latency -v` (expect 2 PASS, < 0.5 s).
3. Create `tools/attest_latency.py`; run `python3 -B -m tools.attest_latency`; capture real output.
4. Create `docs/results/attest-latency-2026-12-16.md` filled with the captured numbers, scope definition, environment, and honest-claims block.
5. Edit `docs/architecture.md:12` with the measured wording (final numbers from step 3) and add the `docs/README.md` §1 routing row.
6. Run `make check` (expect 566 tests, ≈ 5.2 s) and re-verify doc links resolve.
7. `git diff --stat` + `git diff --cached --check`; stage the files by name; commit `[sub-millisecond] …`; produce the slice-handoff report.