"""Independent durability checks for agent-sandbox 4846e9c (task 1.6, D14, D39, D54).

Run from the root of the reviewed checkout:

    python3 -B reviews/claude-4846e9c/durability_review.py

Synthetic inputs only, temporary directories, no workloads. Each check asserts the
behaviour that task 1.6 promises (durable queue, fail-closed host admission).
A failing check reproduces a finding; see README.md in this folder.
"""
import errno
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path.cwd()
if not (ROOT / "observe/queue.py").is_file():
    raise SystemExit("Run in the root of the reviewed agent-sandbox checkout.")
sys.path.insert(0, str(ROOT))

import observe.queue as qmod
from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, SaveFailure
from observe.receiver import HostGate, TrustedReceiver


def rec(i):
    return {"n": i, "pad": "x" * 40}


def half_then_enospc():
    """os.write replacement: the first call writes half the buffer, later calls fail."""
    real = os.write
    state = {"calls": 0}

    def fake(fd, data):
        state["calls"] += 1
        if state["calls"] == 1:
            return real(fd, bytes(data[: len(data) // 2]))
        raise OSError(errno.ENOSPC, "No space left on device")
    return fake


def binding(container):
    return Binding(uid(), 1, "a" * 64, "b" * 64, "c" * 64, "bwrap-lab", container)


class Durability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_p1_acknowledged_append_survives_a_partial_write(self):
        """P1: a write that fails half-way must not corrupt later acknowledged records."""
        q = DurableQueue(self.dir / "q.jsonl")
        q.open()
        q.append(rec(1))
        with patch.object(qmod.os, "write", half_then_enospc()):
            with self.assertRaises(SaveFailure):
                q.append(rec(2))
        try:
            q.append(rec(3))            # acknowledged as durable ...
        except SaveFailure:
            q.close()
            return                      # ... or refused: both are acceptable
        survivors = [r["n"] for r in q.replay()]
        q.close()
        self.assertIn(3, survivors, "an acknowledged record was deleted by recovery")

    def test_p1_receiver_keeps_the_evidence_for_its_stop(self):
        """P1 at receiver level: the critical fact behind STOP must stay in the journal."""
        gate = HostGate()
        b = binding("d" * 64)
        src = LocalSource(b, "sensor")
        gate.request(b.run_id)
        rx = TrustedReceiver(b, {"sensor": src.epoch}, self.dir / "q.jsonl", gate=gate)
        rx.ingest("sensor", src.emit("source_ready"))
        with patch.object(qmod.os, "write", half_then_enospc()):
            rx.ingest("sensor", src.emit("write_denied", operation="ftruncate",
                                         proof="notify_denied", target_class="read_only_root",
                                         errno="EPERM"))
        critical = src.emit("write_succeeded", operation="content_delta",
                            proof="watched_inode_delta", target_class="read_only_root")
        rx.ingest("sensor", critical)
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        result = rx.seal(complete=True, verified=True, export_validated=True)
        kept = [r["event_id"] for r in rx.queue.replay()]
        rx.close()
        self.assertEqual(result.action, "STOP_AND_QUARANTINE")
        self.assertIn(critical["event_id"], kept,
                      "STOP was decided but its critical fact is no longer in the journal")

    def test_p2_recovery_does_not_delete_records_after_a_damaged_line(self):
        """P2: one invalid complete line must not make recovery delete later records."""
        path = self.dir / "q.jsonl"
        q = DurableQueue(path)
        q.open()
        for i in range(1, 6):
            q.append(rec(i))
        q.close()
        lines = path.read_bytes().split(b"\n")
        later = b"\n".join(lines[2:5])          # records 3-5, still valid
        lines[1] = lines[1].replace(b'"n":2', b'"n":2,')
        path.write_bytes(b"\n".join(lines))
        q = DurableQueue(path)
        q.open()
        q.close()
        preserved = b"".join(p.read_bytes() for p in self.dir.iterdir() if p.is_file())
        self.assertIn(later, preserved,
                      "valid records after the damaged line were destroyed instead of preserved")

    def test_p3_second_writer_is_refused(self):
        """P3: the single-writer assumption must be enforced, not assumed."""
        path = self.dir / "q.jsonl"
        first = DurableQueue(path)
        first.open()
        second = DurableQueue(path)
        try:
            with self.assertRaises((OSError, RuntimeError),
                                   msg="a second writer opened the same journal"):
                second.open()
        finally:
            second.close()
            first.close()

    def test_p5_unsealed_journal_at_start_drains_the_host(self):
        """P5: a receiver that died before seal() is a monitoring gap after restart (D14)."""
        path = self.dir / "q.jsonl"
        b = binding("d" * 64)
        src = LocalSource(b, "sensor")
        gate = HostGate()
        gate.request(b.run_id)
        rx = TrustedReceiver(b, {"sensor": src.epoch}, path, gate=gate)
        rx.ingest("sensor", src.emit("source_ready"))
        rx.ingest("sensor", src.emit("write_succeeded", operation="content_delta",
                                     proof="watched_inode_delta", target_class="read_only_root"))
        rx.queue.close()                # the process dies here: no seal, no torn tail
        restarted_gate = HostGate()     # a restarted process builds its gate again
        b2 = binding("e" * 64)
        src2 = LocalSource(b2, "sensor")
        rx2 = TrustedReceiver(b2, {"sensor": src2.epoch}, path, gate=restarted_gate)
        rx2.close()
        self.assertTrue(restarted_gate.drained,
                        "the host admits new work although the previous run was never sealed")

    @unittest.skip("P4: known open item (external attestation, task 1.6); kept as documentation")
    def test_p4_tamper_while_receiver_down_is_detected(self):
        path = self.dir / "q.jsonl"
        q = DurableQueue(path)
        q.open()
        for i in range(1, 4):
            q.append({"n": i, "v": "aaaa"})
        q.close()
        path.write_bytes(path.read_bytes().replace(b'"v":"aaaa"', b'"v":"bbbb"', 1))
        q = DurableQueue(path)
        q.open()
        self.assertFalse(q.intact())
        q.close()


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    print(json.dumps({"run": result.testsRun, "failures": len(result.failures),
                      "errors": len(result.errors), "skipped": len(result.skipped)}))
    sys.exit(0 if result.wasSuccessful() else 1)
