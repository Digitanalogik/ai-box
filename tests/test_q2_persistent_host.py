"""Repository-side regressions for the Q2 / P5 persistent host lifecycle.

Synthetic records and temporary directories only; no live agent, privileges or
network. These are the implementation's own error tests for persistent state
corruption, an interrupted state write and a second owner, alongside the
happy-path reconciliation that the independent kit also exercises (D14, D54).
"""
import errno
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from observe.receiver import HostGate


class PersistentHostState(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q2-host-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "host-state"

    def test_unfinished_run_becomes_suspect_on_reopen(self):
        gate = HostGate.open_state(self.folder, create=True)
        job = "c" * 32
        self.assertTrue(gate.request(job))
        gate.close()  # the owner exits with the run still open
        reopened = HostGate.open_state(self.folder, create=False)
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.drained)
        self.assertIn(job, reopened.suspects())
        self.assertTrue(reopened.was_affected(job))
        self.assertFalse(reopened.request("d" * 32))
        self.assertFalse(reopened.resolve("a" * 64))  # suspect not accounted
        self.assertTrue(reopened.account(job))
        self.assertTrue(reopened.drained)  # stays drained until resolution
        self.assertTrue(reopened.resolve("a" * 64))
        reopened.close()
        fresh = HostGate.open_state(self.folder, create=False)
        self.addCleanup(fresh.close)
        self.assertFalse(fresh.drained)
        self.assertTrue(fresh.was_affected(job))  # affected history preserved

    def test_clean_completed_attempt_permits_healthy_restart(self):
        gate = HostGate.open_state(self.folder, create=True)
        job = "e" * 32
        self.assertTrue(gate.request(job))
        self.assertTrue(gate.account(job))  # completed and accounted
        gate.close()
        reopened = HostGate.open_state(self.folder, create=False)
        self.addCleanup(reopened.close)
        self.assertFalse(reopened.drained)
        self.assertNotIn(job, reopened.suspects())
        self.assertTrue(reopened.request("f" * 32))

    def test_missing_state_refuses_reopen(self):
        with self.assertRaises(OSError):
            HostGate.open_state(self.root / "absent", create=False)

    def test_folder_without_state_file_refuses_reopen(self):
        self.folder.mkdir()  # provisioned dir, interrupted before first write
        with self.assertRaises(RuntimeError):
            HostGate.open_state(self.folder, create=False)

    def test_corrupt_state_refuses_reopen(self):
        gate = HostGate.open_state(self.folder, create=True)
        gate.close()
        (self.folder / "host-state.json").write_bytes(b"{not valid json")
        with self.assertRaises(RuntimeError):
            HostGate.open_state(self.folder, create=False)

    def test_create_refuses_existing_folder_without_modifying_it(self):
        gate = HostGate.open_state(self.folder, create=True)
        gate.close()
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with self.assertRaises(OSError):
            HostGate.open_state(self.folder, create=True)
        after = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        self.assertEqual(before, after)

    def test_second_owner_cannot_issue_contradictory_admission(self):
        first = HostGate.open_state(self.folder, create=True)
        self.addCleanup(first.close)
        with self.assertRaises(OSError):
            HostGate.open_state(self.folder, create=False)

    def test_interrupted_state_write_keeps_last_committed_state(self):
        gate = HostGate.open_state(self.folder, create=True)
        job = "a" * 32
        self.assertTrue(gate.request(job))
        gate.close()
        committed = (self.folder / "host-state.json").read_bytes()
        owner = HostGate.open_state(self.folder, create=False)
        # A crash during the next durable write must not corrupt the state.
        with patch("observe.receiver.os.replace",
                   side_effect=OSError(errno.EIO, "interrupted rename")):
            with self.assertRaises(OSError):
                owner.account(job)
        owner.close()
        self.assertEqual((self.folder / "host-state.json").read_bytes(), committed)
        reopened = HostGate.open_state(self.folder, create=False)
        self.addCleanup(reopened.close)
        self.assertIn(job, reopened.suspects())  # still the last committed run
        self.assertTrue(reopened.drained)


if __name__ == "__main__":
    unittest.main()