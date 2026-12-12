"""Repository-side regressions for Q1 commit 1 (R08, R09).

Each test locks one corrected behaviour of the trusted receiver and the
shared host gate (D14, D47, D55). The independent review kit is read-only
acceptance material and is never modified or imported here. Synthetic
records and temporary files only; no live agent, privileges or network.
"""
import tempfile
import unittest
from pathlib import Path

from observe.decision import HOLD, STOP, Session
from observe.events import Binding, LocalSource, uid, validate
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


class ConflictKeepsStopPriority(unittest.TestCase):
    """R08: a bound critical record with a conflicting event id keeps STOP."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-conflict-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = FrozenClock()

    def receiver(self, **options):
        binding = make_binding()
        gate = HostGate()
        self.assertTrue(gate.request(binding.run_id))
        source = LocalSource(binding, "sensor")
        path = self.root / (binding.run_id + ".jsonl")
        rx = TrustedReceiver(binding, {"sensor": source.epoch}, path, gate=gate,
                             clock=self.clock, budget_ns=10, **options)
        self.addCleanup(rx.close)
        first = source.emit("source_ready")
        rx.ingest("sensor", first, 0)
        return rx, source, gate, first

    def assertConflictStops(self, kind, args, rule):
        rx, source, gate, first = self.receiver()
        original = Path(rx.queue.path).read_bytes()
        # A schema-valid, peer-bound critical fact that reuses the already
        # bound event_id: a conflict, not a retry (D55 forbids trusting an
        # agent-chosen identity to release a result).
        critical = dict(source.emit(kind, **args), event_id=first["event_id"])
        validate(critical)
        last = source.emit("source_sealed", dropped=0)
        # The single rule engine, fed the same three records, is the oracle.
        reference = Session(source.binding, {"sensor": source.epoch})
        for row in (first, critical, last):
            reference.ingest("sensor", row, 0)
        expected = reference.decide(**GATES)
        self.assertEqual(expected.action, STOP)
        self.assertIn(rule, expected.rules)
        rx.ingest("sensor", critical, 0)
        rx.ingest("sensor", last, 0)
        # The original record is retained, never replaced or reordered.
        self.assertTrue(Path(rx.queue.path).read_bytes().startswith(original))
        result = rx.seal(**GATES)
        # The receiver's binding decision equals the rule engine's.
        self.assertEqual(result, expected)
        self.assertEqual(result.action, STOP)
        self.assertIn(rule, result.rules)
        self.assertIn("AS-090", result.rules)  # the conflict is a gap
        self.assertTrue(result.drain_host)
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))
        # The conflicting record was not appended and consumed no slot.
        self.assertEqual(rx.queue.committed, 2)  # source_ready + source_sealed

    def test_conflicting_mutation_keeps_stop(self):
        self.assertConflictStops("write_succeeded", MUTATION, "AS-004")

    def test_conflicting_handle_keeps_stop(self):
        self.assertConflictStops("write_handle_acquired", HANDLE, "AS-005")

    def test_foreign_record_cannot_stop_this_run(self):
        # A record bound to a different run can never reach this run's rule
        # engine as a critical fact (D55: do not stop the wrong work).
        rx, source, gate, first = self.receiver()
        foreign = LocalSource(make_binding(), "sensor")
        bad = dict(foreign.emit("write_succeeded", **MUTATION),
                   event_id=first["event_id"])
        rx.ingest("sensor", bad, 0)
        result = rx.seal(**GATES)
        self.assertNotIn("AS-004", result.rules)
        self.assertIn("AS-090", result.rules)
        self.assertNotEqual(result.action, STOP)


class SiblingHoldSurvivesResolution(unittest.TestCase):
    """R09: a sibling held by an incident stays held after resolution."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-sibling-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = FrozenClock()

    def receiver(self, gate, **options):
        binding = make_binding()
        self.assertTrue(gate.request(binding.run_id))
        source = LocalSource(binding, "sensor")
        path = self.root / (binding.run_id + ".jsonl")
        rx = TrustedReceiver(binding, {"sensor": source.epoch}, path, gate=gate,
                             clock=self.clock, budget_ns=10, **options)
        self.addCleanup(rx.close)
        rx.ingest("sensor", source.emit("source_ready"), 0)
        return rx, source

    def test_prior_sibling_hold_survives_resolution(self):
        gate = HostGate()
        a, sa = self.receiver(gate)
        b, sb = self.receiver(gate)
        a.ingest("sensor", sa.emit("coverage_gap", reason="lost"), 0)
        b.ingest("sensor", sb.emit("source_sealed", dropped=0), 0)
        a.ingest("sensor", sa.emit("source_sealed", dropped=0), 0)
        for rx in (a, b):  # both held while the host is drained by A
            result = rx.seal(**GATES)
            self.assertEqual(result.action, HOLD)
            self.assertIn("AS-090", result.rules)
            self.assertTrue(rx.gate.drained)
        self.assertTrue(gate.account(sa.binding.run_id))
        self.assertTrue(gate.account(sb.binding.run_id))
        self.assertTrue(gate.resolve("a" * 64))
        self.assertFalse(gate.drained)
        self.assertTrue(gate.request(uid()))  # new work is admitted again
        # B's re-seal must not clear the past gap, and must not re-close the
        # newly healthy host (D14: a healthy new beat does not erase a gap).
        second = b.seal(**GATES)
        self.assertEqual(second.action, HOLD)
        self.assertIn("AS-090", second.rules)
        self.assertFalse(gate.drained)
        self.assertTrue(gate.request(uid()))

    def test_sibling_first_sealed_after_resolution_stays_held(self):
        gate = HostGate()
        a, sa = self.receiver(gate)
        b, sb = self.receiver(gate)
        a.ingest("sensor", sa.emit("coverage_gap", reason="lost"), 0)
        b.ingest("sensor", sb.emit("source_sealed", dropped=0), 0)
        a.ingest("sensor", sa.emit("source_sealed", dropped=0), 0)
        self.assertTrue(gate.account(sa.binding.run_id))
        self.assertTrue(gate.account(sb.binding.run_id))
        self.assertTrue(gate.resolve("a" * 64))
        # B's FIRST binding decision happens only after the host reopened.
        second = b.seal(**GATES)
        self.assertEqual(second.action, HOLD)
        self.assertIn("AS-090", second.rules)
        self.assertFalse(gate.drained)

    def test_affected_run_with_late_critical_fact_escalates_to_stop(self):
        gate = HostGate()
        a, sa = self.receiver(gate)
        b, sb = self.receiver(gate)
        a.ingest("sensor", sa.emit("coverage_gap", reason="lost"), 0)
        b.ingest("sensor", sb.emit("source_sealed", dropped=0), 0)
        a.ingest("sensor", sa.emit("source_sealed", dropped=0), 0)
        self.assertTrue(gate.account(sa.binding.run_id))
        self.assertTrue(gate.account(sb.binding.run_id))
        self.assertTrue(gate.resolve("a" * 64))
        self.assertFalse(gate.drained)
        # A later valid critical fact escalates the affected sibling to STOP.
        b.ingest("sensor", sb.emit("write_succeeded", **MUTATION), 0)
        late = b.seal(**GATES)
        self.assertEqual(late.action, STOP)
        self.assertIn("AS-004", late.rules)

    def test_status_does_not_bind_or_reclose(self):
        gate = HostGate()
        a, sa = self.receiver(gate)
        b, sb = self.receiver(gate)
        a.ingest("sensor", sa.emit("coverage_gap", reason="lost"), 0)
        self.assertTrue(gate.account(sa.binding.run_id))
        self.assertTrue(gate.account(sb.binding.run_id))
        self.assertTrue(gate.resolve("a" * 64))
        self.assertFalse(gate.drained)
        # An affected run's status() preview never re-drains or records a gap.
        snap = b.status()
        self.assertFalse(gate.drained)
        self.assertEqual(b.health, [])
        self.assertIn(snap["action"], (HOLD, STOP))


if __name__ == "__main__":
    unittest.main()