"""Repository-side regressions for Q1 commit 2 (P1, P3, R11, delivery).

Synthetic records and temporary files only; no live agent, privileges or
network. These lock the corrected storage behaviour of DurableQueue and
TrustedReceiver (D14, D39, D54): one enforced writer, a failed append rolled
back to a verifiable safe boundary, and no false acknowledgement.
"""
import errno
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, SaveFailure
from observe.receiver import HostGate, TrustedReceiver

ROOT = Path(__file__).resolve().parent.parent
DENIAL = dict(target_class="read_only_root", operation="ftruncate",
              proof="notify_denied", errno="EPERM")


def binding():
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)


def rec(i):
    return {"n": i, "pad": "x" * 40}


def half_then_enospc():
    """os.write replacement: first call writes half, later calls fail ENOSPC."""
    real = os.write
    state = {"calls": 0}

    def fake(fd, data):
        state["calls"] += 1
        if state["calls"] == 1:
            return real(fd, bytes(data[: len(data) // 2]))
        raise OSError(errno.ENOSPC, "No space left on device")
    return fake


def child_opens(path):
    """Spawn an independent process that tries to open the journal."""
    script = (
        "import sys\n"
        "from observe.queue import DurableQueue\n"
        "q = DurableQueue(sys.argv[1])\n"
        "try:\n"
        "    q.open()\n"
        "    print('OPENED')\n"
        "except (OSError, RuntimeError):\n"
        "    print('REFUSED')\n"
        "finally:\n"
        "    q.close()\n"
    )
    done = subprocess.run([sys.executable, "-B", "-c", script, str(path)],
                          capture_output=True, text=True, timeout=30, cwd=str(ROOT))
    return done.stdout.strip() == "OPENED"


class SingleWriter(unittest.TestCase):
    """P3: one writer per journal, enforced not assumed (D54)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-writer-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "q.jsonl"

    def test_second_writer_refused_in_process(self):
        first = DurableQueue(self.path)
        first.open()
        self.addCleanup(first.close)
        second = DurableQueue(self.path)
        with self.assertRaises((OSError, RuntimeError)):
            second.open()
        # A refused open leaks no descriptor: closing is a safe no-op.
        second.close()

    def test_second_process_refused_while_first_alive(self):
        first = DurableQueue(self.path)
        first.open()
        self.addCleanup(first.close)
        first.append(rec(1))
        self.assertFalse(child_opens(self.path))

    def test_second_process_allowed_after_first_releases(self):
        first = DurableQueue(self.path)
        first.open()
        first.append(rec(1))
        first.close()  # the writing process exits and releases the lock
        self.assertTrue(child_opens(self.path))


class PartialWriteRollback(unittest.TestCase):
    """P1/R11: a failed append rolls back to a verifiable safe boundary."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-partial-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "q.jsonl"

    def test_short_write_then_enospc_preserves_acknowledged_rows(self):
        q = DurableQueue(self.path)
        q.open()
        self.addCleanup(q.close)
        q.append(rec(1))
        with patch("observe.queue.os.write", half_then_enospc()):
            with self.assertRaises(SaveFailure):
                q.append(rec(2))
        self.assertEqual(q.committed, 1)  # the partial record consumed no slot
        q.append(rec(3))
        self.assertEqual([r["n"] for r in q.replay()], [1, 3])

    def test_one_slot_fsync_failure_never_replays_two(self):
        with DurableQueue(self.path, max_entries=1) as q:
            with patch("observe.queue.os.fsync",
                       side_effect=OSError(errno.EIO, "fixture")):
                with self.assertRaises(SaveFailure):
                    q.append(rec(1))
            q.append(rec(2))  # the safe rollback reuses the one slot
            rows = q.replay()
        self.assertEqual(rows, [rec(2)])

    def test_transient_failure_before_bytes_stored_once_after_repair(self):
        q = DurableQueue(self.path, fail_appends=1)
        q.open()
        self.addCleanup(q.close)
        with self.assertRaises(SaveFailure):
            q.append(rec(1))
        self.assertEqual(q.committed, 0)  # no byte was written
        q.append(rec(1))  # a retry after repair stores exactly once
        self.assertEqual([r["n"] for r in q.replay()], [1])


class DeliveryAccounting(unittest.TestCase):
    """R11: a write that failed is not an acknowledged identity (D55)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q1-delivery-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_failed_write_is_not_marked_seen(self):
        b = binding()
        gate = HostGate()
        self.assertTrue(gate.request(b.run_id))
        src = LocalSource(b, "sensor")
        rx = TrustedReceiver(b, {"sensor": src.epoch}, self.dir / "q.jsonl",
                             gate=gate, clock=lambda: 0)
        self.addCleanup(rx.close)
        rx.ingest("sensor", src.emit("source_ready"))
        lost = src.emit("write_denied", **DENIAL)
        with patch("observe.queue.os.write", half_then_enospc()):
            rx.ingest("sensor", lost)  # storage fails; not acknowledged
        self.assertEqual(rx.queue.committed, 1)  # only source_ready stored
        rx.ingest("sensor", lost)  # after repair, stored once, not a false dup
        self.assertEqual(rx.queue.committed, 2)


if __name__ == "__main__":
    unittest.main()