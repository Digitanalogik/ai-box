"""Local fault-injection checks for the Q2 design. No host paths or services.
Run from the target project's root. Some failures are expected on 2e5c258.
"""
import errno
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.getcwd())
from observe.decision import HOLD, STOP
from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver

def fault():
    return OSError(errno.ENOSPC, "simulated storage error")

class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = self.root / "host"
        self.g = self.open_gate(True)

    def open_gate(self, create=False):
        gate = HostGate.open_state(self.host, create=create)
        self.addCleanup(gate.close)
        return gate

    def prepare(self):
        b = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "d"*64)
        self.assertTrue(self.g.request(b.run_id))
        src = LocalSource(b, "sensor")
        self.now = 1
        self.r = TrustedReceiver(b, {"sensor": src.epoch}, self.root / "journal",
                                 gate=self.g, clock=lambda: self.now, budget_ns=10)
        self.addCleanup(self.r.close)
        self.r.ingest("sensor", src.emit("source_ready"))
        return src.emit("write_succeeded", operation="content_delta",
                        proof="watched_inode_delta", target_class="read_only_root")

    def urgent(self, late=False, foreign=False):
        event = self.prepare()
        if late:
            self.now += 20
        if foreign:
            event["source_epoch"] = uid()
        escaped = None
        with patch("os.fsync", side_effect=fault()):
            try:
                self.r.ingest("sensor", event)
            except OSError as exc:
                escaped = exc.errno
        snap = self.r.status()
        print(self._testMethodName, "before retry", escaped, snap, flush=True)
        self.assertEqual(snap["action"], HOLD if foreign else STOP)
        self.assertIsNone(escaped)
        self.assertTrue(self.g.drained)
        self.assertFalse(self.g.request(uid()))
        self.assertEqual(snap["committed"], 1)
        self.assertIn("gate_persist_failure", snap["health"])
        if not foreign:
            self.r.ingest("sensor", event)
            self.r.ingest("sensor", event)
            self.assertEqual(self.r.status()["accepted"], 2)
            self.assertEqual(self.r.status()["committed"], 2)
            self.assertEqual(self.r.seal().action, STOP)

    def test_decide_before_retry(self):
        self.urgent()

    def test_late_critical_and_full_disk(self):
        self.urgent(late=True)

    def test_foreign_must_not_stop(self):
        self.urgent(foreign=True)

    def test_failed_resolve_blocks_after_reopen(self):
        self.g.drain()
        sync = os.fsync
        def fail_dir(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise fault()
            return sync(fd)
        with patch("os.fsync", side_effect=fail_dir):
            with self.assertRaises(OSError):
                self.g.resolve("a"*64)
        memory = self.g.drained
        self.g.close()
        reopened = self.open_gate()
        admitted = reopened.request(uid())
        print("resolve failed", "drained in memory", memory, "new work after reopen", admitted, flush=True)
        self.assertFalse(admitted)

    def test_unacknowledged_account_cannot_enable_resolve(self):
        rid = uid()
        self.assertTrue(self.g.request(rid))
        self.g.drain()
        with patch("os.fsync", side_effect=fault()):
            with self.assertRaises(OSError):
                self.g.account(rid)
        # Proposed strict contract. Unacknowledged accounting needs reconciliation.
        self.assertFalse(self.g.resolve("a"*64), "unconfirmed account allowed resolve")

    def test_gate_refuses_contradictory_state(self):
        # Local structural consistency is checkable independently of P4.
        self.g.close()
        state = self.host / "host-state.json"
        value = json.loads(state.read_bytes())
        value.update(suspects=[uid()], drained=False, open=[])
        state.write_text(json.dumps(value))
        try:
            reopened = self.open_gate()
        except (ValueError, RuntimeError, OSError):
            return
        self.assertFalse(reopened.request(uid()), "a suspect and open admission coexist")

    def test_failing_reopen_scan_holds_admission(self):
        # The file opens cleanly but the subsequent attribution scan fails.
        # This is an in-memory lab gate, a separate case from durable recovery.
        self.prepare()
        self.r.close()
        gate = HostGate()
        b = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "b"*64)
        src = LocalSource(b, "sensor")
        with patch("observe.queue.DurableQueue.replay",side_effect=OSError(errno.EIO,"scan")):
            try:
                rx = TrustedReceiver(b, {"sensor":src.epoch}, self.root / "journal", gate=gate)
            except (OSError, RuntimeError):
                pass
            else:
                self.addCleanup(rx.close)
        self.assertFalse(gate.request(uid()), "failed evidence scan permits new work")

    def test_committed_resolution_allows_fresh_work(self):
        self.g.drain()
        self.assertTrue(self.g.resolve("a"*64))
        self.g.close()
        self.assertTrue(self.open_gate().request(uid()))

if __name__ == "__main__":
    unittest.main(verbosity=2)
