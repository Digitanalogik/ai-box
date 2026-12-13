"""Non-privileged regression tests for the joint Q2 intake contract."""
import errno
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from observe.decision import HOLD, STOP
from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver

FULL = OSError(errno.ENOSPC, "simulated storage error")


class JointReceiver(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = self.root / "host"
        self.gate = self.owner(create=True)

    def owner(self, create=False):
        gate = HostGate.open_state(self.host, create=create)
        self.addCleanup(gate.close)
        return gate

    def setup_rx(self):
        b = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "4"*64)
        self.assertTrue(self.gate.request(b.run_id))
        self.src = LocalSource(b, "sensor")
        self.rx = TrustedReceiver(b, {"sensor": self.src.epoch}, self.root / "j",
                                  gate=self.gate, max_entries=2)
        self.addCleanup(self.rx.close)
        self.rx.ingest("sensor", self.src.emit("source_ready"))

    def critical(self):
        return self.src.emit("write_succeeded", operation="content_delta",
                             proof="watched_inode_delta", target_class="read_only_root")

    def test_decide_on_correlated_write_failure_and_redeliver_once(self):
        self.setup_rx()
        record = self.critical()
        with patch("os.fsync", side_effect=FULL):
            self.rx.ingest("sensor", record)
            self.assertEqual(self.rx.status()["action"], STOP)
            self.assertEqual(self.rx.status()["committed"], 1)
            self.assertIn("gate_persist_failure", self.rx.status()["health"])
            self.assertEqual(self.rx.seal().action, STOP)
        self.rx.ingest("sensor", record)
        self.rx.ingest("sensor", record)
        self.assertEqual((self.rx.accepted, self.rx.queue.committed), (2, 2))
        self.assertFalse(self.gate.request(uid()))

    def test_overflow_preserves_late_stop_and_bounds_history(self):
        self.setup_rx()
        for i in range(150):
            self.rx.ingest("sensor", self.src.emit("write_denied", operation="openat",
                           target_class="workspace", errno="EROFS", proof="syscall_exit"))
        self.assertEqual(self.rx.status()["action"], HOLD)
        self.rx.ingest("sensor", self.critical())
        self.assertEqual(self.rx.seal().action, STOP)
        self.assertGreater(self.rx.health_omitted, 0)
        self.assertLessEqual(len(self.rx.health), 64)
        for store in [self.rx.session.seen, self.rx.session.by_seq, self.rx._identified]:
            self.assertLessEqual(len(store), self.rx.limit)
        self.assertEqual(self.rx.queue.committed, 2)

    def test_reuse_denied_after_clean_reopen(self):
        first = uid()
        self.assertTrue(self.gate.request(first))
        self.assertTrue(self.gate.account(first))
        self.gate.close()
        reopened = self.owner()
        self.assertFalse(reopened.request(first))
        self.assertTrue(reopened.request(uid()))

    def test_owner_generation_limit_does_not_forget_ids(self):
        with patch.object(HostGate, "LIMIT", 1):
            self.assertTrue(self.gate.request("a"))
            self.assertTrue(self.gate.account("a"))
            self.assertFalse(self.gate.request("a"))
            self.assertFalse(self.gate.request("b"))

    def test_no_progress_cannot_publish(self):
        path = self.host / "host-state.json"
        previous = path.read_bytes()
        with patch("os.write", return_value=0), self.assertRaises(OSError):
            self.gate.request(uid())
        self.assertEqual(path.read_bytes(), previous)
        self.assertTrue(self.gate.drained)
        self.gate.close()
        self.assertTrue(self.owner().drained)

    def test_failed_relaxation_stays_blocked_over_two_restarts(self):
        self.gate.drain()
        with patch.object(self.gate, "_sync_folder", side_effect=FULL), self.assertRaises(OSError):
            self.gate.resolve("a"*64)
        self.gate.close()
        for _ in range(2):
            gate = self.owner()
            self.assertTrue(gate.drained)
            self.assertFalse(gate.request(uid()))
            gate.close()

    def test_failed_idle_drain_is_also_detectable(self):
        with patch("os.fsync", side_effect=FULL), self.assertRaises(OSError):
            self.gate.drain()
        self.gate.close()
        self.assertTrue(self.owner().drained)

    def test_reject_duplicate_and_unmigrated_state(self):
        self.gate.close()
        path = self.host / "host-state.json"
        good = path.read_text()
        for text in ['{"version":2,' + good[1:], json.dumps(dict(json.loads(good), version=1))]:
            path.write_text(text)
            with self.assertRaises(RuntimeError):
                self.owner()

    def test_closed_owner_rejects_mutations(self):
        self.gate.close()
        for method, args in [(self.gate.drain, ()), (self.gate.mark_unfinished, ("x",)),
                             (self.gate.account, ("x",)), (self.gate.resolve, ("a"*64,))]:
            with self.assertRaises(RuntimeError):
                method(*args)
        self.assertFalse(self.gate.request("x"))
