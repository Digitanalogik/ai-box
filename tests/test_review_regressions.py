"""Repository-side regressions for the independent review of 0884d58.

Each test locks one corrected behaviour of the trusted receiver and the
shared host gate (D14, D39, D47, D54). The review file itself is read-only
acceptance material and is never modified or imported here.
"""
import errno
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observe.decision import HOLD, READY, STOP
from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, SaveFailure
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


class DeliveryReviewFixes(unittest.TestCase):
    """R04-R05: validation, duplicates and deadlines resolved first."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="review-delivery-")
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
        ready = source.emit("source_ready")
        rx.ingest("sensor", ready)
        return rx, source, gate, ready

    # R04: a schema-invalid record bound to the right channel is neither
    # accepted, queued, nor a heartbeat; it locks the host.
    def test_schema_invalid_record_is_not_accepted(self):
        rx, source, _, _ = self.receiver()
        bad = dict(source.emit("source_sealed", dropped=0),
                   unexpected="synthetic")
        self.clock.now = 4
        rx.ingest("sensor", bad)
        self.assertEqual((rx.queue.committed, rx.accepted,
                          rx.watchdog.beats["sensor"], rx.gate.drained),
                         (1, 1, 0, True))

    # R04: the deadline of the previous message is checked before a new
    # beat is accepted; a late valid packet does not erase the silence.
    def test_late_packet_after_deadline_still_gaps(self):
        rx, source, _, _ = self.receiver()
        self.clock.now = 11  # budget 10, the poller has not run yet
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        rx.heartbeat_check()
        result = rx.seal(**GATES)
        self.assertEqual(result.action, HOLD)
        self.assertTrue(result.drain_host)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))

    # R05: an exact retry is free: no queue slot, no accepted bump, no
    # watchdog movement, and the final decision stays READY.
    def test_identical_retry_is_free(self):
        rx, source, _, first = self.receiver(max_entries=2)
        rx.ingest("sensor", dict(first))
        self.assertEqual((rx.accepted, rx.queue.committed), (1, 1))
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        result = rx.seal(**GATES)
        self.assertEqual(result.action, READY)
        self.assertFalse(rx.gate.drained)

    # R05: redelivery keeps the original record: received_at, position
    # and bytes are untouched; nothing is restamped or reordered. The
    # 120 s correlation window in the policy is not touched by this.
    def test_retry_keeps_original_received_at(self):
        rx, source, _, first = self.receiver()
        before = Path(rx.queue.path).read_bytes()
        rx.ingest("sensor", dict(first))  # exact redelivery
        raw = Path(rx.queue.path).read_bytes()
        self.assertEqual(raw, before)
        queued = json.loads(raw.splitlines()[0])
        self.assertEqual(queued["received_at"], first["received_at"])
        self.assertEqual(queued["event_id"], first["event_id"])

    # R05: a conflicting record (same id, different body) does not
    # replace the original; it is refused and locks the host.
    def test_conflicting_record_does_not_replace(self):
        rx, source, _, first = self.receiver()
        conflict = dict(first, event="source_sealed", dropped=0)
        rx.ingest("sensor", conflict)
        self.assertEqual([e.reason for e in rx.health], ["ambiguous"])
        self.assertEqual(rx.queue.committed, 1)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))


class StorageReviewFixes(unittest.TestCase):
    """R06-R07: tamper-evident queue and uniform failure handling."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="review-storage-")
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
        ready = source.emit("source_ready")
        rx.ingest("sensor", ready)
        return rx, source, gate, ready

    # R06: seal compares the ordered material read back from disk with
    # what was received; a same-length, schema-valid change is caught.
    # The digest is an in-process single-writer guard; independent
    # external attestation stays open (review fix 3).
    def test_tampered_record_detected_at_seal(self):
        rx, source, _, _ = self.receiver()
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        path = Path(rx.queue.path)
        rows = path.read_bytes().splitlines(keepends=True)
        record = json.loads(rows[0])
        old_id = record["event_id"]
        new_id = ("a" if old_id[0] != "a" else "b") + old_id[1:]
        rows[0] = rows[0].replace(old_id.encode(), new_id.encode(), 1)
        path.write_bytes(b"".join(rows))  # temporary journal only
        result = rx.seal(**GATES)
        self.assertEqual(result.action, HOLD)
        self.assertIn("AS-090", result.rules)
        self.assertTrue(result.drain_host)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))

    # R06: reordered valid rows are caught by the order-aware digest.
    def test_reordered_rows_detected_at_seal(self):
        rx, source, _, _ = self.receiver()
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        path = Path(rx.queue.path)
        rows = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(reversed(rows)))
        result = rx.seal(**GATES)
        self.assertEqual(result.action, HOLD)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))

    # R07: a complete JSON record without a trailing newline is reported
    # as an uncertain tail: never a negative torn count, never a NUL
    # byte, and repeated opens stay stable without mutating data again.
    def test_complete_json_without_newline(self):
        path = self.root / "no-newline.jsonl"
        path.write_bytes(b'{"n":1}\n{"n":2}')
        q = DurableQueue(path)
        self.addCleanup(q.close)
        stats = q.open()
        content = path.read_bytes()
        self.assertGreaterEqual(stats.torn_bytes, 0)
        self.assertNotIn(b"\x00", content)
        self.assertTrue(stats.torn_bytes > 0 or stats.committed == 2)
        self.assertEqual(q.replay(), q.replay())
        again = q.open()
        self.assertEqual(again.committed, stats.committed)
        self.assertEqual(path.read_bytes(), content)

    # R07: a recovery read failure locks the shared host even though the
    # error propagates.
    def test_recovery_read_failure_locks_host(self):
        rx, source, _, _ = self.receiver()
        rx.ingest("sensor", source.emit("source_sealed", dropped=0))
        with patch("observe.queue.os.read",
                   side_effect=OSError(errno.EIO, "synthetic")):
            with self.assertRaises(OSError):
                rx.seal(**GATES)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))

    # R07: the shared gate is live before the first queue operation, so
    # an open failure cannot leave admission open.
    def test_open_failure_locks_host(self):
        gate = HostGate()
        binding = make_binding()
        self.assertTrue(gate.request(binding.run_id))
        try:
            rx = TrustedReceiver(binding, {"sensor": uid()}, self.root, gate=gate)
        except OSError:
            pass  # self.root is a directory, not a queue file
        else:
            rx.close()
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))

    # R07: a write that makes no progress fails closed instead of
    # spinning forever.
    def test_non_progressing_write_fails_closed(self):
        q = DurableQueue(self.root / "q.jsonl")
        q.open()
        self.addCleanup(q.close)
        with patch("observe.queue.os.write", return_value=0):
            with self.assertRaises(SaveFailure):
                q.append({"n": 1})

    # R07: the directory entry of a NEW queue file is synced at creation;
    # a repeated open of an existing clean file syncs nothing again.
    def test_new_queue_file_directory_entry_synced(self):
        path = self.root / "fresh.jsonl"
        with patch("observe.queue.os.fsync") as fsync:
            q = DurableQueue(path)
            self.assertEqual(q.open().committed, 0)
            self.assertGreaterEqual(fsync.call_count, 1)
            q.append({"n": 1})
            q.close()
        with patch("observe.queue.os.fsync") as again:
            q2 = DurableQueue(path)
            self.assertEqual(q2.open().committed, 1)
            q2.close()
        self.assertEqual(again.call_count, 0)


if __name__ == "__main__":
    unittest.main()