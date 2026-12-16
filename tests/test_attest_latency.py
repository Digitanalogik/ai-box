"""Sub-millisecond feasibility check for the pre-key attestation claim (I3).

Verifies the mechanism behind docs/architecture.md invariant 2 at the median
(p50) latency: single-sample outliers (GC/scheduler, observed up to ~3.2 ms
on a quiet workstation) are tolerated by design. This is a mechanism
feasibility check, not a p99/service-level claim (I10).
"""
import os
import statistics
import time
import unittest

from orchestrator import attest
from tests.test_orchestrator_attest import GOOD, SPEC

CLAIM_US = 1000.0  # the documented "<1 ms" bound (docs/architecture.md, I3)


def _percentiles(samples_ns):
    ordered = sorted(samples_ns)
    return (statistics.median(ordered) / 1000.0,
            ordered[int(len(ordered) * 0.95)] / 1000.0,
            ordered[-1] / 1000.0)


class AttestLatency(unittest.TestCase):
    def _time(self, call, repeats):
        clock = time.perf_counter_ns
        samples = []
        for _ in range(repeats):
            start = clock()
            call()
            samples.append(clock() - start)
        return _percentiles(samples)

    def test_snapshot_check_is_sub_millisecond(self):
        # S-A: pure verdict computation over in-memory evidence (~25 us p50).
        attest.attest_snapshot(GOOD, SPEC)
        p50, p95, peak = self._time(lambda: attest.attest_snapshot(GOOD, SPEC), 600)
        self.assertLess(p50, CLAIM_US,
                        "snapshot check p50=%.1f us p95=%.1f us max=%.1f us"
                        % (p50, p95, peak))

    def test_live_pid_evidence_path_is_sub_millisecond(self):
        # S-B: full pinned /proc read + verdict path (unmocked). On a host PID
        # the verdict is legitimately False (spec mismatch), but all three
        # checks, the SHA-256, every procfs read and the PID re-verification
        # still execute, so the timing is honest.
        attest.attest_pid(os.getpid(), SPEC)
        p50, p95, peak = self._time(lambda: attest.attest_pid(os.getpid(), SPEC), 150)
        self.assertLess(p50, CLAIM_US,
                        "attest_pid p50=%.1f us p95=%.1f us max=%.1f us"
                        % (p50, p95, peak))


if __name__ == "__main__":
    unittest.main()