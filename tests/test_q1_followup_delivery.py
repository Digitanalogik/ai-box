"""Repository-side regressions for the Q1 follow-up, commit 1 (R13, R14).

Synthetic records and temporary files only; no live agent, privileges or
network. R13 separates an identified-and-evaluated event from its storage
acknowledgement, so an exact redelivery after a transient failure is a
storage retry only and never refreshes liveness (D55). R14 makes an
observational read positional and the write cursor verified, so a read fault
can never overwrite an acknowledged prefix (D39, D54).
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


def io_failure():
    return OSError(errno.EIO, "synthetic local error")


class StorageRetry(unittest.TestCase):
    """R13: an exact storage retry is not a new beat and not a new event."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-retry-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.jsonl"
        self.now = 0
        self.gate = HostGate()
        self.binding = Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64,
                               "simulation", "4" * 64)
        self.src = LocalSource(self.binding, "sensor")
        self.assertTrue(self.gate.request(self.binding.run_id))

    def receiver(self, **kw):
        rx = TrustedReceiver(self.binding, {"sensor": self.src.epoch},
                             self.path, gate=self.gate, budget_ns=10,
                             clock=lambda: self.now, **kw)
        self.addCleanup(rx.close)
        return rx

    def test_storage_retry_does_not_refresh_liveness(self):
        rx = self.receiver(fail_appends=1)
        event = self.src.emit("source_ready")
        rx.ingest("sensor", event)
        # The first write failed: nothing is durable and the beat is the
        # registration time, not a fresh acknowledgement.
        self.assertEqual((rx.queue.committed, rx.watchdog.beats["sensor"]),
                         (0, 0))
        self.assertTrue(self.gate.drained)  # a failed write is a gap
        # Storage recovers; the exact redelivery is a storage retry only.
        self.now = 6
        rx.ingest("sensor", dict(event))
        self.assertEqual(rx.queue.replay(), [event])
        self.assertEqual(rx.queue.committed, 1)
        # The retry added no unique event and moved no watchdog.
        self.assertEqual((rx.accepted, rx.watchdog.beats["sensor"]), (1, 0))
        self.assertTrue(self.gate.drained)  # the historical gap stays closed
        # At t=11 the original silence is still overdue: the beat never moved.
        self.now = 11
        self.assertEqual((rx.watchdog.beats["sensor"],
                          rx.watchdog.overdue(self.now)), (0, ("sensor",)))

    def test_exact_durable_redelivery_is_free(self):
        rx = self.receiver()
        event = self.src.emit("source_ready")
        rx.ingest("sensor", event)
        self.now = 6
        rx.ingest("sensor", dict(event))
        self.assertEqual((rx.watchdog.beats["sensor"], rx.queue.committed,
                          rx.accepted, rx.gate.drained), (0, 1, 1, False))


class ReadCursor(unittest.TestCase):
    """R14: a failed observational read never overwrites an acknowledged prefix."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-cursor-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.jsonl"

    def test_failed_replay_does_not_overwrite_prior_ack(self):
        with DurableQueue(self.path) as q:
            q.append({"n": 1})
            before = self.path.read_bytes()
            # Fault-inject the primitive replay() actually uses (pread), and
            # the sequential one too, so the check is API-independent.
            with patch("observe.queue.os.read", side_effect=io_failure()), \
                 patch("observe.queue.os.pread", side_effect=io_failure()):
                try:
                    q.replay()
                except FAIL:
                    pass
            try:
                q.append({"n": 2})
            except FAIL:
                # Refusing further appends is also safe: the prefix is intact.
                self.assertEqual(self.path.read_bytes(), before)
            else:
                self.assertTrue(
                    self.path.read_bytes().startswith(before),
                    "acknowledged data changed after a read error")
                self.assertEqual(q.replay(), [{"n": 1}, {"n": 2}])


if __name__ == "__main__":
    unittest.main()