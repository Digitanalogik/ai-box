"""Repository-side regressions for the Q2 / P5 receiver restart integration.

Synthetic records and temporary directories only; no live agent, privileges or
network. A restarted receiver that reopens a journal already holding another
run's unsealed records cannot vouch for that session: it closes admission and
identifies the old trusted run. A new queue filename never reopens a
persistent host, and only explicit account()+resolve() clears it (D14, D54).
"""
import tempfile
import unittest
from pathlib import Path

from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver


def binding():
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)


class ReceiverRestart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q2-restart-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_foreign_unsealed_journal_closes_admission_and_names_old_run(self):
        path = self.root / "journal.jsonl"
        old_b = binding()
        old_src = LocalSource(old_b, "sensor")
        old_gate = HostGate()
        self.assertTrue(old_gate.request(old_b.run_id))
        rx = TrustedReceiver(old_b, {"sensor": old_src.epoch}, path, gate=old_gate)
        rx.ingest("sensor", old_src.emit("source_ready"))
        rx.ingest("sensor", old_src.emit("coverage_gap", reason="lost"))
        rx.close()  # the old process dies before seal; the journal is unsealed
        new_gate = HostGate()
        new_b = binding()
        new_src = LocalSource(new_b, "sensor")
        rx2 = TrustedReceiver(new_b, {"sensor": new_src.epoch}, path, gate=new_gate)
        self.addCleanup(rx2.close)
        self.assertTrue(new_gate.drained)
        self.assertIn(old_b.run_id, new_gate.suspects())
        self.assertFalse(new_gate.request(new_b.run_id))

    def test_unsealed_journal_at_start_drains_the_host(self):
        path = self.root / "journal.jsonl"
        b = Binding(uid(), 1, "d" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)
        src = LocalSource(b, "sensor")
        gate = HostGate()
        self.assertTrue(gate.request(b.run_id))
        rx = TrustedReceiver(b, {"sensor": src.epoch}, path, gate=gate)
        rx.ingest("sensor", src.emit("source_ready"))
        rx.ingest("sensor", src.emit("write_succeeded", operation="content_delta",
                     proof="watched_inode_delta", target_class="read_only_root"))
        rx.close()  # no seal, no torn tail
        restarted = HostGate()
        b2 = Binding(uid(), 1, "e" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)
        src2 = LocalSource(b2, "sensor")
        rx2 = TrustedReceiver(b2, {"sensor": src2.epoch}, path, gate=restarted)
        rx2.close()
        self.assertTrue(restarted.drained)

    def test_new_queue_filename_does_not_reopen_persistent_host(self):
        folder = self.root / "host-state"
        gate = HostGate.open_state(folder, create=True)
        old = binding().run_id
        self.assertTrue(gate.request(old))
        gate.close()  # exits with the run unfinished
        reopened = HostGate.open_state(folder, create=False)
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.drained)
        self.assertIn(old, reopened.suspects())
        # A brand new journal file must not clear the persistent host.
        b = binding()
        src = LocalSource(b, "sensor")
        with TrustedReceiver(b, {"sensor": src.epoch}, self.root / "brand-new.jsonl",
                             gate=reopened) as rx:
            rx.ingest("sensor", src.emit("source_ready"))
            self.assertTrue(reopened.drained)
            self.assertIn(old, reopened.suspects())
            self.assertFalse(reopened.request(uid()))


if __name__ == "__main__":
    unittest.main()