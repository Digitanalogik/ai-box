#!/usr/bin/env python3
"""Claude review probes for Qwen's Q1 follow-up and Q2 admission (head 2e5c258).

Run from the repository root as an unprivileged user:
    python3 -B /path/to/q2_review.py -v
Each test states one requirement. A failure is a finding; a skip documents a
known limitation together with what was measured. No privileges, network or
real runtime. Temporary directories only.
"""
import errno
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

sys.path.insert(0, os.getcwd())
from observe.decision import STOP  # noqa: E402
from observe.events import Binding, LocalSource, uid  # noqa: E402
from observe.receiver import HostGate, TrustedReceiver  # noqa: E402

CRITICAL = dict(operation="content_delta", proof="watched_inode_delta",
                target_class="read_only_root")
ENOSPC = OSError(errno.ENOSPC, "No space left on device")


def binding(container="d" * 64):
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", container)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="q2-claude-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def persistent(self):
        gate = HostGate.open_state(self.root / "host", create=True)
        self.addCleanup(gate.close)
        return gate


class CorrelatedFailure(Base):
    """N1/N2: one full disk hits the journal and the persistent gate together."""

    def run_critical_under_enospc(self, gate):
        b = binding()
        src = LocalSource(b, "sensor")
        self.assertTrue(gate.request(b.run_id))
        rx = TrustedReceiver(b, {"sensor": src.epoch}, self.root / "j.jsonl", gate=gate)
        self.addCleanup(rx.close)
        rx.ingest("sensor", src.emit("source_ready"))
        critical = src.emit("write_succeeded", **CRITICAL)
        escaped = None
        with mock.patch("os.fsync", side_effect=ENOSPC):
            try:
                rx.ingest("sensor", critical)
            except OSError as exc:
                escaped = exc
        return rx, critical, escaped

    def test_n1_control_in_memory_gate_keeps_stop(self):
        rx, _, escaped = self.run_critical_under_enospc(HostGate())
        self.assertIsNone(escaped)
        self.assertEqual(rx.seal(complete=True).action, STOP)

    def test_n1_persistent_gate_keeps_stop_on_full_disk(self):
        rx, critical, escaped = self.run_critical_under_enospc(self.persistent())
        rx.ingest("sensor", critical)  # the disk recovered; even a redelivery
        result = rx.seal(complete=True)
        self.assertEqual(result.action, STOP,
                         f"critical fact lost: exception {escaped!r} escaped ingest, "
                         f"seal says {result.action} {result.rules}")

    def test_n2_seal_returns_its_decision_when_the_gate_cannot_persist(self):
        gate = self.persistent()
        b = binding()
        src = LocalSource(b, "sensor")
        self.assertTrue(gate.request(b.run_id))
        rx = TrustedReceiver(b, {"sensor": src.epoch}, self.root / "j.jsonl", gate=gate)
        self.addCleanup(rx.close)
        rx.ingest("sensor", src.emit("source_ready"))
        rx.ingest("sensor", src.emit("write_succeeded", **CRITICAL))
        try:
            with mock.patch("os.fsync", side_effect=ENOSPC):
                result = rx.seal(complete=True)  # no source_sealed: the gate must drain
        except OSError as exc:
            self.fail(f"seal() raised {exc!r}: the STOP decision never reached the caller")
        self.assertEqual(result.action, STOP)


class Restart(Base):
    """N3: the same run's receiver restarts over its own journal."""

    def test_n3_same_run_restart_closes_admission_at_open(self):
        path = self.root / "j.jsonl"
        b = binding()
        src = LocalSource(b, "sensor")
        gate = HostGate()
        self.assertTrue(gate.request(b.run_id))
        rx = TrustedReceiver(b, {"sensor": src.epoch}, path, gate=gate)
        rx.ingest("sensor", src.emit("source_ready"))
        rx.ingest("sensor", src.emit("write_succeeded", **CRITICAL))
        rx.close()  # receiver dies before seal
        restarted = HostGate()  # in-memory gate rebuilt, as in the lab harness
        src2 = LocalSource(b, "sensor")  # same run, new epoch
        rx2 = TrustedReceiver(b, {"sensor": src2.epoch}, path, gate=restarted)
        self.addCleanup(rx2.close)
        self.assertTrue(restarted.drained,
                        "admission stays open until seal() after a same-run restart; "
                        f"new work admitted: {restarted.request(uid())}")

    def test_n3_control_process_restart_with_persistent_gate(self):
        folder = self.root / "host"
        gate = HostGate.open_state(folder, create=True)
        b = binding()
        self.assertTrue(gate.request(b.run_id))
        gate.close()
        reopened = HostGate.open_state(folder, create=False)
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.drained)
        self.assertIn(b.run_id, reopened.suspects())


CHILD = textwrap.dedent("""
    import os, signal, sys, time
    sys.path.insert(0, os.getcwd())
    from observe.receiver import HostGate
    gate = HostGate.open_state(sys.argv[1], create=False)
    assert gate.request(sys.argv[2])
    print("held", flush=True)
    if sys.argv[3] == "kill":
        os.kill(os.getpid(), signal.SIGKILL)
    time.sleep(30)
""")


class ProcessCrash(Base):
    """N5: a real SIGKILL of the owner, not close()."""

    def child(self, folder, run, mode):
        proc = subprocess.Popen([sys.executable, "-B", "-c", CHILD, str(folder), run, mode],
                                stdout=subprocess.PIPE, text=True, cwd=os.getcwd())
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait(),
                                 proc.stdout.close()))
        self.assertEqual(proc.stdout.readline().strip(), "held")
        return proc

    def test_n5_killed_owner_releases_lock_and_run_becomes_suspect(self):
        folder = self.root / "host"
        HostGate.open_state(folder, create=True).close()
        run = uid()
        proc = self.child(folder, run, "kill")
        self.assertEqual(proc.wait(timeout=10), -signal.SIGKILL)
        gate = HostGate.open_state(folder, create=False)
        self.addCleanup(gate.close)
        self.assertTrue(gate.drained)
        self.assertEqual(gate.suspects(), (run,))

    def test_n5_live_owner_in_another_process_blocks_a_second_owner(self):
        folder = self.root / "host"
        HostGate.open_state(folder, create=True).close()
        proc = self.child(folder, uid(), "hold")
        with self.assertRaises(OSError):
            HostGate.open_state(folder, create=False)
        proc.kill()
        proc.wait()
        HostGate.open_state(folder, create=False).close()


class StateFile(Base):
    """N4, N6-N8: the admission state file and its write path."""

    def test_n4_rolled_back_state_file_is_refused(self):
        folder = self.root / "host"
        gate = HostGate.open_state(folder, create=True)
        before = (folder / "host-state.json").read_bytes()  # clean, just provisioned
        run = uid()
        self.assertTrue(gate.request(run))
        gate.drain()           # an incident: the run is now suspect and affected
        gate.close()
        (folder / "host-state.json").write_bytes(before)  # an older valid copy
        reopened = HostGate.open_state(folder, create=False)
        drained, affected = reopened.drained, reopened.was_affected(run)
        admitted = reopened.request(uid())
        reopened.close()
        self.skipTest(f"known limitation (P4 class, no anchoring): rollback accepted; "
                      f"after restore drained={drained} affected={affected} "
                      f"new work admitted={admitted}")

    def test_n6_mutation_after_close_is_not_silently_dropped(self):
        folder = self.root / "host"
        gate = HostGate.open_state(folder, create=True)
        gate.close()
        try:
            gate.drain()
        except Exception:
            return  # refusing is acceptable
        reopened = HostGate.open_state(folder, create=False)
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.drained, "drain() after close() was accepted but not persisted")

    def test_n7_run_id_is_single_use(self):
        gate = HostGate()
        self.assertTrue(gate.request("run-a"))
        self.assertTrue(gate.account("run-a"))
        self.assertFalse(gate.request("run-a"), "a finished run_id was admitted again")

    def test_n8_short_state_write_never_replaces_the_state(self):
        folder = self.root / "host"
        gate = HostGate.open_state(folder, create=True)
        self.addCleanup(gate.close)
        committed = (folder / "host-state.json").read_bytes()
        real_write = os.write

        def half(fd, data):
            return real_write(fd, bytes(data)[: max(1, len(data) // 2)])
        with mock.patch("observe.receiver.os.write", side_effect=half):
            try:
                gate.request(uid())
            except OSError:
                pass
        now = (folder / "host-state.json").read_bytes()
        try:
            json.loads(now)
            valid = True
        except ValueError:
            valid = False
        self.assertTrue(valid or now == committed,
                        f"a short write replaced the state with {len(now)} bytes of invalid JSON")

    def test_n9_failed_persist_leaves_no_phantom_admission(self):
        gate = self.persistent()
        run = uid()
        with mock.patch("observe.receiver.os.replace", side_effect=OSError(errno.EIO, "eio")):
            with self.assertRaises(OSError):
                gate.request(run)
        gate.drain()
        self.assertNotIn(run, gate.suspects(),
                         "a request that failed to persist still became an open, suspect run")


class Bounds(Base):
    """N10: memory stays bounded once the queue is full."""

    def test_n10_identified_events_stay_bounded_after_queue_full(self):
        b = binding()
        src = LocalSource(b, "sensor")
        gate = HostGate()
        self.assertTrue(gate.request(b.run_id))
        rx = TrustedReceiver(b, {"sensor": src.epoch}, self.root / "j.jsonl", gate=gate,
                             max_entries=2)
        self.addCleanup(rx.close)
        rx.ingest("sensor", src.emit("source_ready"))
        for _ in range(2000):
            rx.ingest("sensor", src.emit("write_denied", operation="openat",
                                         target_class="workspace", errno="EROFS",
                                         proof="syscall_exit"))
        self.assertLessEqual(len(rx._identified), 64,
                             f"{len(rx._identified)} event ids held in memory with a 2-row queue")


if __name__ == "__main__":
    unittest.main()
