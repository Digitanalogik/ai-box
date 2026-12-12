"""Repository-side regressions for the independent review of 0884d58.

Each test locks one corrected behaviour of the trusted receiver and the
shared host gate (D14, D39, D47, D54). The review file itself is read-only
acceptance material and is never modified or imported here.
"""
import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observe.decision import HOLD, READY, STOP
from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver

MUTATION = dict(operation="content_delta", proof="watched_inode_delta",
                target_class="read_only_root")
HANDLE = dict(operation="close_write", proof="close_write",
              target_class="read_only_root")
GATES = dict(complete=True, verified=True, export_validated=True)


class FrozenClock:
    def __init__(self, now=0):
        self.now = now

    def __call__(self):
        return self.now


def make_binding():
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)


class ReceiverReviewFixes(unittest.TestCase):
    """R01-R03: engine reachability, gap propagation, gate binding."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="review-regression-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = FrozenClock()

    def receiver(self, *, gate=None, **options):
        binding = make_binding()
        gate = gate if gate is not None else HostGate()
        self.assertTrue(gate.request(binding.run_id))
        source = LocalSource(binding, "sensor")
        path = self.root / (binding.run_id + ".jsonl")
        rx = TrustedReceiver(binding, {"sensor": source.epoch}, path, gate=gate,
                             clock=self.clock, budget_ns=10, **options)
        self.addCleanup(rx.close)
        rx.ingest("sensor", source.emit("source_ready"))
        return rx, source, gate

    def sealed(self, rx, source):
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        return rx.seal(**GATES)

    def assertHeld(self, rx, result, action=HOLD, rule=None):
        self.assertEqual(result.action, action)
        self.assertIn("AS-090", result.rules)
        self.assertTrue(result.drain_host)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))
        if rule:
            self.assertIn(rule, result.rules)

    # R01: a verified critical fact must stop the host even when the
    # durable write could not be acknowledged. Only the queue ack is
    # withheld; the single rule engine still sees the fact.
    def test_queue_full_mutation_still_stops(self):
        rx, source, _ = self.receiver(max_entries=1)
        rx.ingest("sensor", source.emit("write_succeeded", **MUTATION))
        self.assertHeld(rx, rx.seal(**GATES), STOP, "AS-004")

    def test_queue_full_handle_still_stops(self):
        rx, source, _ = self.receiver(max_entries=1)
        rx.ingest("sensor", source.emit("write_handle_acquired", **HANDLE))
        self.assertHeld(rx, rx.seal(**GATES), STOP, "AS-005")

    def test_fsync_failure_mutation_still_stops(self):
        rx, source, _ = self.receiver()
        critical = source.emit("write_succeeded", **MUTATION)
        with patch("observe.queue.os.fsync",
                   side_effect=OSError(errno.EIO, "synthetic")):
            rx.ingest("sensor", critical)
        self.assertHeld(rx, self.sealed(rx, source), STOP, "AS-004")

    # R02: a real session gap must close admission immediately; the final
    # decision must drain the host; a missing final ack stays sticky.
    def test_coverage_gap_closes_admission_immediately(self):
        rx, source, gate = self.receiver()
        rx.ingest("sensor", source.emit("coverage_gap", reason="lost"))
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))

    def test_dropped_records_hold(self):
        rx, source, _ = self.receiver()
        rx.ingest("sensor", source.emit("source_sealed", dropped=1))
        self.assertHeld(rx, rx.seal(**GATES))

    def test_skipped_message_holds(self):
        rx, source, _ = self.receiver()
        source.emit("coverage_gap", reason="lost")  # emitted, never delivered
        self.assertHeld(rx, self.sealed(rx, source))

    def test_missing_final_ack_holds_and_drains(self):
        rx, _, _ = self.receiver()
        self.assertHeld(rx, rx.seal(**GATES))

    def test_missing_final_ack_is_sticky(self):
        rx, source, _ = self.receiver()
        self.assertEqual(rx.seal(**GATES).action, HOLD)
        self.assertHeld(rx, self.sealed(rx, source))

    # R03: a suspect host keeps the hold even for a healthy sibling run,
    # while a critical fact still keeps STOP priority on a closed host.
    def test_suspect_sibling_is_not_ready(self):
        gate = HostGate()
        a, _, _ = self.receiver(gate=gate)
        b, source, _ = self.receiver(gate=gate)
        a.ingest("sensor", {"source": "sensor"})  # fails peer binding
        self.assertIn(source.binding.run_id, gate.suspects())
        self.assertHeld(b, self.sealed(b, source))

    def test_critical_fact_stops_closed_host(self):
        gate = HostGate()
        a, _, _ = self.receiver(gate=gate)
        b, source, _ = self.receiver(gate=gate)  # both admitted while open
        a.ingest("sensor", {"source": "sensor"})  # drains the shared gate
        self.assertEqual(self.sealed(b, source).action, HOLD)
        b.ingest("sensor", source.emit("write_succeeded", **MUTATION))
        late = b.seal(**GATES)
        self.assertEqual(late.action, STOP)
        self.assertIn("AS-004", late.rules)

    # Wiring: the final decision's drain_host must reach the shared gate;
    # a clean run must not.
    def test_clean_run_does_not_drain(self):
        rx, source, gate = self.receiver()
        result = self.sealed(rx, source)
        self.assertEqual(result.action, READY)
        self.assertFalse(result.drain_host)
        self.assertFalse(gate.drained)
        self.assertTrue(gate.request(uid()))

    # Fix 1.4: status() is an in-progress query; seal() is binding.
    def test_status_does_not_bind(self):
        rx, source, gate = self.receiver()
        snap = rx.status()
        self.assertEqual(snap["action"], HOLD)  # unsealed preview adds AS-090
        self.assertFalse(gate.drained)
        self.assertEqual(rx.health, [])
        self.assertEqual(self.sealed(rx, source).action, READY)


if __name__ == "__main__":
    unittest.main()