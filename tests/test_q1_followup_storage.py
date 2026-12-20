"""Repository-side regressions for the Q1 follow-up, commit 2 (R15-R17).

Synthetic records and temporary files only; no live agent, privileges or
network. R15 keeps a writer unavailable when its rollback also fails, R16
closes admission on a damaged complete row and never truncates the retained
evidence, and R17 applies one row bound at append, recover and replay and
converts a limit or I/O failure into a sticky gap and a closed gate
(D14, D39, D54).
"""
import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, QueueFull, SaveFailure
from observe.receiver import HostGate, TrustedReceiver

FAIL = (OSError, SaveFailure, QueueFull)
OK = dict(complete=True, verified=True, export_validated=True)
DAMAGED = b'{"n":1}\n{"n":bad}\n{"n":3}\n'


def io_failure():
    return OSError(errno.EIO, "synthetic local error")


class UncertainRollback(unittest.TestCase):
    """R15: a rollback that also fails keeps the writer unavailable."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-rollback-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.jsonl"

    def test_failed_rollback_does_not_free_a_slot(self):
        with DurableQueue(self.path, max_entries=1) as q:
            with patch("observe.queue.os.ftruncate", side_effect=io_failure()), \
                 patch("observe.queue.os.fsync", side_effect=io_failure()):
                with self.assertRaises(SaveFailure):
                    q.append({"n": 1})
            # The boundary is uncertain, so the writer refuses a second row
            # rather than sharing the one slot with an unacknowledged row.
            with self.assertRaises(FAIL):
                q.append({"n": 2})


class DamagedSegment(unittest.TestCase):
    """R16: a damaged complete row closes admission and keeps its bytes."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-damaged2-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.jsonl"
        self.gate = HostGate()
        self.binding = Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64,
                               "simulation", "4" * 64)
        self.src = LocalSource(self.binding, "sensor")
        self.assertTrue(self.gate.request(self.binding.run_id))

    def test_damaged_row_closes_admission_at_open(self):
        self.path.write_bytes(DAMAGED)
        rx = TrustedReceiver(self.binding, {"sensor": self.src.epoch},
                             self.path, gate=self.gate, clock=lambda: 0)
        self.addCleanup(rx.close)
        self.assertTrue(self.gate.drained)
        self.assertFalse(self.gate.request(uid()))
        self.assertEqual(self.path.read_bytes(), DAMAGED)  # evidence kept

    def test_damaged_segment_refuses_writes_and_keeps_evidence(self):
        self.path.write_bytes(DAMAGED)
        q = DurableQueue(self.path)
        self.addCleanup(q.close)
        self.assertTrue(q.open().damaged)
        with patch("observe.queue.os.write", side_effect=io_failure()):
            with self.assertRaises(FAIL):
                q.append({"n": 4})
        # A rollback may never truncate pre-existing damaged evidence.
        self.assertEqual(self.path.read_bytes(), DAMAGED)


class RowLimit(unittest.TestCase):
    """R17: one row bound at append/recover/replay; a limit closes admission."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-limit-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.jsonl"
        self.gate = HostGate()
        self.binding = Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64,
                               "simulation", "4" * 64)
        self.src = LocalSource(self.binding, "sensor")
        self.assertTrue(self.gate.request(self.binding.run_id))

    def receiver(self, **kw):
        rx = TrustedReceiver(self.binding, {"sensor": self.src.epoch},
                             self.path, gate=self.gate, budget_ns=10,
                             clock=lambda: 0, **kw)
        self.addCleanup(rx.close)
        return rx

    def test_append_rejects_an_overlong_row(self):
        with DurableQueue(self.path, max_row_bytes=16) as q:
            with self.assertRaises(FAIL):
                q.append({"n": "x" * 40})
            self.assertEqual((q.committed, self.path.read_bytes()), (0, b""))

    def test_oversize_incomplete_tail_is_reported_at_replay(self):
        with DurableQueue(self.path, max_row_bytes=16) as q:
            q.append({"n": 1})
            with self.path.open("ab") as stream:
                stream.write(b"x" * 40)
            before = self.path.read_bytes()
            with self.assertRaises(SaveFailure):
                q.replay()
            self.assertEqual(self.path.read_bytes(), before)

    def test_limit_failure_on_open_drains(self):
        original = b'{"n":"' + b"x" * 60 + b'"}\n'
        self.path.write_bytes(original)
        try:
            self.receiver(max_row_bytes=16)
        except FAIL:
            pass
        self.assertTrue(self.gate.drained)
        self.assertFalse(self.gate.request(uid()))
        self.assertEqual(self.path.read_bytes(), original)

    def test_limit_failure_on_seal_drains(self):
        rx = self.receiver(max_row_bytes=2048)
        rx.ingest("sensor", self.src.emit("source_ready"))
        rx.ingest("sensor", self.src.emit("source_sealed", dropped=0))
        self.assertEqual(rx.queue.committed, 2)
        with self.path.open("ab") as stream:
            stream.write(b'{"n":"' + b"x" * 2100 + b'"}\n')
        before = self.path.read_bytes()
        try:
            verdict = rx.seal(**OK)
        except FAIL:
            pass
        else:
            self.assertEqual(verdict.action, "HOLD")
            self.assertIn("AS-090", verdict.rules)
        self.assertTrue(self.gate.drained)
        self.assertFalse(self.gate.request(uid()))
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()