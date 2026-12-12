"""Repository-side regressions for Q1 commit 3 (P2, R10, R12, row bound).

Synthetic records and temporary files only; no live agent, privileges or
network. These lock the corrected recovery/reading behaviour (D39, D54):
replay() is observational, a damaged complete row keeps its evidence, the
binding decision verifies journal identity, and a single row is bounded.
"""
import tempfile
import unittest
from pathlib import Path

from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, SaveFailure
from observe.receiver import HostGate, TrustedReceiver

HOLD = "HOLD"
GATES = dict(complete=True, verified=True, export_validated=True)


def binding():
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)


class ObservationalReplay(unittest.TestCase):
    """R10: replay() never changes bytes or consumes the loss signal."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-replay-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_replay_does_not_truncate_a_torn_tail(self):
        path = self.dir / "q.jsonl"
        path.write_bytes(b'{"n":1}\n{"n":2}\n')
        q = DurableQueue(path)
        q.open()
        self.addCleanup(q.close)
        with path.open("ab") as stream:
            stream.write(b'{"unfinished":')
        before = path.read_bytes()
        rows = q.replay()  # observational: no truncate, no raise
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(rows, [{"n": 1}, {"n": 2}])
        # The loss is still signalled by recovery, not erased by replay.
        self.assertGreater(q.recover().torn_bytes, 0)

    def test_replay_is_repeatable_without_mutation(self):
        path = self.dir / "q.jsonl"
        q = DurableQueue(path)
        q.open()
        self.addCleanup(q.close)
        q.append({"n": 1})
        q.append({"n": 2})
        before = path.read_bytes()
        self.assertEqual(q.replay(), [{"n": 1}, {"n": 2}])
        self.assertEqual(q.replay(), [{"n": 1}, {"n": 2}])
        self.assertEqual(path.read_bytes(), before)


class DamagedRowPreserved(unittest.TestCase):
    """P2: a damaged complete row keeps its bytes and the later rows."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-damaged-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_recovery_keeps_later_rows_and_flags_damage(self):
        path = self.dir / "q.jsonl"
        q = DurableQueue(path)
        q.open()
        for i in range(1, 6):
            q.append({"n": i, "pad": "x" * 40})
        q.close()
        lines = path.read_bytes().split(b"\n")
        later = b"\n".join(lines[2:5])
        lines[1] = lines[1].replace(b'"n":2', b'"n":2,')
        path.write_bytes(b"\n".join(lines))
        q = DurableQueue(path)
        stats = q.open()
        self.addCleanup(q.close)
        self.assertIn(later, path.read_bytes())  # later rows not deleted
        self.assertTrue(stats.damaged)           # persistent issue flagged
        self.assertEqual(stats.committed, 1)     # only the row before damage
        self.assertEqual(stats.torn_bytes, 0)    # not a torn-tail signal


class RotationBlocksReview(unittest.TestCase):
    """R12: the binding decision requires the journal identity to hold."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-rotate-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def receiver(self):
        b = binding()
        gate = HostGate()
        self.assertTrue(gate.request(b.run_id))
        src = LocalSource(b, "sensor")
        rx = TrustedReceiver(b, {"sensor": src.epoch},
                             self.dir / (b.run_id + ".jsonl"), gate=gate,
                             clock=lambda: 0)
        self.addCleanup(rx.close)
        rx.ingest("sensor", src.emit("source_ready"))
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        return rx, src, Path(rx.queue.path)

    def test_unannounced_rotation_holds_and_drains(self):
        rx, src, path = self.receiver()
        path.rename(self.dir / "rotated.jsonl")
        path.write_bytes(b"")  # a new file at the registered name
        verdict = rx.seal(**GATES)
        self.assertEqual(verdict.action, HOLD)
        self.assertIn("AS-090", verdict.rules)
        self.assertTrue(verdict.drain_host)
        self.assertTrue(rx.gate.drained)
        self.assertFalse(rx.gate.request(uid()))

    def test_missing_journal_holds_and_drains(self):
        rx, src, path = self.receiver()
        path.unlink()
        verdict = rx.seal(**GATES)
        self.assertEqual(verdict.action, HOLD)
        self.assertIn("AS-090", verdict.rules)
        self.assertTrue(rx.gate.drained)


class OverlongRowRejected(unittest.TestCase):
    """A single row is bounded; a limit error never deletes evidence."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-rowlimit-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_overlong_row_raises_without_deleting(self):
        path = self.dir / "q.jsonl"
        big = b'{"n":9,"pad":"' + b"x" * 200 + b'"}\n'
        original = b'{"n":1}\n' + big
        path.write_bytes(original)
        q = DurableQueue(path, max_row_bytes=64)
        with self.assertRaises(SaveFailure):
            q.open()
        # The evidence is preserved even though parsing was rejected.
        self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()