"""Measure pre-key attestation latency to verify the sub-millisecond claim (I10).

Usage: python3 -B -m tools.attest_latency [--repeats N] [--pid PID]

Scopes (both unmocked; verdicts are reported, not asserted):
  S-A attest_snapshot: verdict computation over in-memory evidence.
  S-B attest_pid: full pinned /proc/<pid> read + verdict path. On a host PID
      the verdict is legitimately False (spec mismatch) while the mechanism
      still executes fully.

Freeze orchestration (`docker pause`/`inspect`), the
`proc_plus_docker_inspect` fallback, container startup and key issuance are
excluded from the claim. Prints p50/p95/max; exits 0 only when both scopes
hold p50 < 1000 us.
"""
import argparse
import os
import platform
import statistics
import time

from orchestrator import attest
from tests.test_orchestrator_attest import GOOD, SPEC

CLAIM_US = 1000.0


def _time_scope(call, repeats):
    clock = time.perf_counter_ns
    samples = []
    for _ in range(repeats):
        start = clock()
        call()
        samples.append(clock() - start)
    ordered = sorted(samples)
    return (statistics.median(ordered) / 1000.0,
            ordered[int(len(ordered) * 0.95)] / 1000.0,
            ordered[-1] / 1000.0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=1000)
    parser.add_argument("--pid", type=int, default=os.getpid())
    args = parser.parse_args(argv)
    if args.repeats < 10:
        parser.error("--repeats must be >= 10")

    print("host: python %s / %s / %s cores"
          % (platform.python_version(), platform.release(), os.cpu_count()))
    snapshot_ok = attest.attest_snapshot(GOOD, SPEC).ok
    live_ok = attest.attest_pid(args.pid, SPEC).ok
    scopes = (
        ("S-A attest_snapshot (check)", 3 * args.repeats,
         lambda: attest.attest_snapshot(GOOD, SPEC)),
        ("S-B attest_pid (full /proc path)", args.repeats,
         lambda: attest.attest_pid(args.pid, SPEC)),
    )
    print("%-36s %8s %9s %9s %9s" % ("scope", "repeats", "p50_us", "p95_us", "max_us"))
    ok = True
    for name, repeats, call in scopes:
        p50, p95, peak = _time_scope(call, repeats)
        ok = ok and p50 < CLAIM_US
        print("%-36s %8d %9.1f %9.1f %9.1f" % (name, repeats, p50, p95, peak))
    print("live verdicts: snapshot=%s pid=%s (False on a host PID is expected)"
          % (snapshot_ok, live_ok))
    print("claim p50 < %.0f us: %s" % (CLAIM_US, "PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())