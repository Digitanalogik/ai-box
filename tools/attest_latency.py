"""Measure pre-key attestation latency on real held containers (I3 claim, I10 evidence).

Usage: python3 -B -m tools.attest_latency [--repeats N]

Requires Docker. Runs the Tier-2 suite (tests.test_e2e_docker) unchanged and,
each time the orchestrator attests a real paused container, re-times the
production call DockerOrchestrator._attest_container N times on that same
container. The first call's result is returned to the suite untouched.

Scope: _attest_container only (direct /proc/<pid> attempt, plus the in-process
proc_plus_docker_inspect resolver on rootful Docker). Excludes container
start, the `docker pause`/`inspect` freeze (_ensure_frozen) and key issuance.
Repeats run on a warm, already-paused container: treat them as a lower bound
for a first cold call. Operator evidence tool, not a release gate.
"""
import argparse
import os
import platform
import statistics
import time
import unittest

from orchestrator import docker_driver


def _pct(samples_ns):
    s = sorted(samples_ns)
    return (statistics.median(s) / 1e3, s[int(len(s) * 0.95)] / 1e3, s[-1] / 1e3)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=300)
    args = parser.parse_args(argv)
    if args.repeats < 20:
        parser.error("--repeats must be >= 20")
    os.environ["SANDBOX_RUN_DOCKER_TESTS"] = "1"

    rows = []
    original = docker_driver.DockerOrchestrator._attest_container

    def timed(self, pid, spec, inspect_data, expected_mounts):
        result = original(self, pid, spec, inspect_data, expected_mounts)
        with open(f"/proc/{pid}/mountinfo", "rb") as fh:
            mounts = len(fh.read().splitlines())
        samples = []
        for _ in range(args.repeats):
            start = time.perf_counter_ns()
            original(self, pid, spec, inspect_data, expected_mounts)
            samples.append(time.perf_counter_ns() - start)
        rows.append((result[1], result[0].ok, mounts) + _pct(samples))
        return result

    docker_driver.DockerOrchestrator._attest_container = timed
    try:
        suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_e2e_docker")
        outcome = unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        docker_driver.DockerOrchestrator._attest_container = original

    print("host: python %s / %s / %s cores / repeats per container %d"
          % (platform.python_version(), platform.release(), os.cpu_count(), args.repeats))
    print("%-26s %-5s %6s %9s %9s %9s" % ("mode", "ok", "mounts", "p50_us", "p95_us", "max_us"))
    for mode, ok, mounts, p50, p95, peak in rows:
        print("%-26s %-5s %6d %9.1f %9.1f %9.1f" % (mode, ok, mounts, p50, p95, peak))
    for label, want in (("verified (ok=True)", True), ("rejected (ok=False)", False)):
        sel = [r for r in rows if r[1] is want]
        if sel:
            print("%s: %d containers, p50 range %.1f-%.1f us, p95 range %.1f-%.1f us"
                  % (label, len(sel), min(r[3] for r in sel), max(r[3] for r in sel),
                     min(r[4] for r in sel), max(r[4] for r in sel)))
    print("tier2 suite: %s (%d tests)" % ("OK" if outcome.wasSuccessful() else "FAILED",
                                        outcome.testsRun))
    return 0 if outcome.wasSuccessful() and rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
