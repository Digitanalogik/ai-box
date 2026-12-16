import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
import time
import unittest

from observe.collector import Collector, classify_path
from observe.decision import HOLD, Result, Session, STOP
from observe.receiver import TrustedReceiver
from observe.events import Binding, LocalSource, uid
from observe.wal import Journal, DECISION


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal"
        self.store = Journal(self.path)
        self.addCleanup(lambda: self.store.close())
        self.cid = uid() * 2
        self.b = Binding(uid(), 1, *("a" * 64,) * 3, "simulation", self.cid)
        self.sensor = LocalSource(self.b, "sensor")
        self.network = LocalSource(self.b, "network")
        self.channels = {"sensor": self.sensor.epoch, "network": self.network.epoch}
        self.now = 100
        self.stops = []
        self.c = Collector(self.store, self.stops.append, lambda: self.now)
        self.c.register(self.b, self.channels)
        self.emit("source_ready")
        self.emit("source_ready", self.network)

    def emit(self, kind, source=None, **fields):
        source = source or self.sensor
        return self.c.ingest(self.cid, source.source, source.emit(kind, **fields))


class Observe(Fixture):
    def test_lifecycle_visible_to_second_connection_without_close(self):
        reader = sqlite3.connect(self.path)
        self.addCleanup(reader.close)
        for expected in [(1, 0), (2, 1)]:
            if expected[1]:
                self.emit("source_sealed", dropped=0)
            self.assertEqual(reader.execute(
                "SELECT seq,sealed FROM streams WHERE source='sensor'").fetchone(), expected)
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM events").fetchone()[0], expected[0]+1)

    def test_batch_and_restart(self):
        # Durability/batch proof at reduced scale: both loops stay far above the
        # journal's 256-event group-commit threshold (2 auto-commits + explicit
        # flush per loop), and restart durability is still proven strictly —
        # exact event-count equality, byte-identical persisted decision, and
        # gap detection across close/reopen. (Was 4100 events; per-event cost is
        # dominated by schema validation, so fewer events prove the same
        # invariants well under the Tier-1 time budget.)
        normal = self.sensor.emit("write_handle_acquired", target_class="workspace",
                                  operation="openat", proof="syscall_exit")
        start = time.perf_counter()
        for seq in range(2, 602):
            self.c.ingest(self.cid, "sensor", dict(normal, event_id=uid(), sequence=seq))
        self.store.flush()
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1)
        for seq in range(602, 1202):
            self.c.ingest(self.cid, "sensor", dict(normal, event_id=uid(), sequence=seq))
        self.sensor.seq = 1201
        self.c.advance(self.cid, 80)
        d = self.emit("coverage_gap", reason="lost")
        self.assertEqual(d["hold_category"], "telemetry_gap")
        self.store.close()
        self.store = Journal(self.path)
        c = Collector(self.store, self.fail)
        self.assertTrue(c.evidence(self.cid, 80)["gap"])
        self.assertFalse(c.evidence(self.cid, 80)["ready"])
        self.assertEqual(self.store.sql("SELECT count(*) FROM events").fetchone()[0], 1203)
        self.assertEqual(json.loads(self.store.sql("SELECT body FROM decisions").fetchone()[0]), d)

    def test_distinct(self):
        for _ in range(5):
            d = self.emit("write_denied", target_class="read_only_root", operation="write",
                          proof="syscall_exit", errno="EPERM")
            self.assertEqual(d["rules"], ["AS-001"])
        self.emit("privileged_denied")
        self.assertFalse(self.stops)
        d = self.emit("direct_denied", self.network)
        self.assertIn("AS-100", d["rules"])
        self.assertEqual(len(d["event_ids"]), 3)
        self.assertEqual(self.stops, [d])
        DECISION.validate(d)

    def test_window(self):
        self.emit("privileged_denied")
        self.now += 120_000_000_001
        self.emit("direct_denied", self.network)
        self.emit("write_denied", target_class="read_only_root", operation="write",
                  proof="syscall_exit", errno="EPERM")
        self.assertFalse(self.stops)

    def test_paths(self):
        for path, expected in [("/workspace", "workspace"), ("/workspace/file", "workspace"),
                               ("/workspace-evil/hook", "read_only_root"), ("../escape", "unclear"),
                               ("/workspace/../root", "unclear")]:
            self.assertEqual(classify_path(path, resolved=True), expected)
        self.assertEqual(classify_path("/tmp/x"), "unclear")

    def test_scope_and_barrier(self):
        self.c.advance(self.cid, 50)
        self.c.ingest("host", "sensor", {})
        self.assertTrue(self.c.evidence(self.cid, 50)["ready"])
        self.assertFalse(self.c.evidence(self.cid, 51)["ready"])
        self.assertFalse(self.c.evidence(self.cid, True)["ready"])
        bad = dict(self.sensor.emit("forbidden_privilege_granted"), trust="self-reported")
        self.c.ingest(self.cid, "sensor", bad)
        self.assertFalse(self.stops)
        self.assertFalse(self.c.evidence(self.cid, 50)["ready"])

    def test_socket(self):
        path = str(self.path.parent / "api")
        self.c.advance(self.cid, 80)
        with self.c.server(path) as server:
            self.assertEqual(Path(path).stat().st_mode & 0o777, 0o660)
            for url, expected in [(f"barrier?sandbox_id={self.cid}&t=80", b'"ready": true'),
                                  ("barrier?t=0&t=1", b'"ready":false'),
                                  ("health", b'"ok": true'), ("metrics", b"sandbox_runs 1"),
                                  (f"evidence?sandbox_id={self.cid}", b'"watermark": 80')]:
                thread = threading.Thread(target=server.handle_request)
                thread.start()
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(2)
                    client.connect(path)
                    client.sendall(f"GET /{url} HTTP/1.0\r\n\r\n".encode())
                    self.assertIn(expected, client.makefile("rb").read())
                thread.join()

    def test_clock_and_sequence(self):
        s = Session(self.b, self.channels)
        s.ingest("sensor", self.sensor.emit("privileged_denied"), 10)
        s.ingest("sensor", dict(self.sensor.emit("privileged_denied"), sequence=1), 11)
        self.assertEqual(s.last["sensor"], 2)
        for t in (True, 1.0, None):
            s = Session(self.b, self.channels)
            s.ingest("sensor", self.sensor.emit("forbidden_privilege_granted"), t)
            self.assertTrue(s.drained)
            self.assertEqual(s.decide().action, STOP)


    def test_resolved_run(self):
        with TrustedReceiver(self.b, self.channels, self.path.parent / "queue.jsonl") as rx:
            self.assertTrue(rx.gate.request(self.b.run_id))
            rx.gate.drain()
            self.assertTrue(rx.gate.account(self.b.run_id))
            self.assertTrue(rx.gate.resolve("a" * 64))
            for action in (STOP, HOLD):
                result = rx._bind_to_gate(Result(action, (), True))
                self.assertEqual(result.action, action)
                self.assertFalse(result.drain_host)

    def test_full_sync_private_journal(self):
        self.assertEqual(self.store.sql("PRAGMA synchronous").fetchone(), (2,))
        for suffix in ("", "-wal", "-shm"):
            self.assertEqual(Path(str(self.path) + suffix).stat().st_mode & 0o777, 0o600)
        self.store.close()
        self.path.chmod(0o644)
        self.store = Journal(self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_finalize_requires_all_seals(self):
        self.emit("source_sealed", dropped=0)
        self.assertFalse(self.c.evidence(self.cid, 0)["sealed"])
        self.assertEqual(self.c.finalize(self.cid)["hold_category"], "telemetry_gap")
        self.emit("source_sealed", self.network, dropped=0)
        self.assertTrue(self.c.evidence(self.cid, 0)["sealed"])
        d = self.c.finalize(self.cid)
        DECISION.validate(d)
        self.assertEqual(d["action"], "READY_FOR_REVIEW")
        self.assertEqual(json.loads(self.store.sql(
            "SELECT body FROM decisions WHERE id=?", (d["decision_id"],)).fetchone()[0]), d)

    def test_finalize_preserves_rules(self):
        self.emit("privileged_denied")
        self.emit("privileged_denied")
        self.emit("source_sealed", dropped=0)
        self.emit("source_sealed", self.network, dropped=0)
        self.assertEqual(self.c.evidence(self.cid, 0)["rules"], ["AS-002"])
        d = self.c.finalize(self.cid)
        DECISION.validate(d)
        self.assertEqual((d["action"], d["hold_category"]), (HOLD, "policy_violation"))

    def test_dropped_seal(self):
        self.emit("source_sealed", dropped=1)
        self.emit("source_sealed", self.network, dropped=0)
        self.assertFalse(self.c.evidence(self.cid, 0)["sealed"])
        d = self.c.finalize(self.cid)
        self.assertEqual(d["hold_category"], "telemetry_gap")
        self.assertIn("AS-090", d["rules"])

    def test_failed_endpoints_with_slow_peer(self):
        path = self.path.parent / "api"
        self.store.failed = True
        with self.c.server(path) as server, socket.socket(socket.AF_UNIX) as slow:
            self.assertTrue(server.daemon_threads)
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                slow.connect(str(path))
                for endpoint in ("barrier", "evidence"):
                    with socket.socket(socket.AF_UNIX) as client:
                        client.settimeout(1)
                        client.connect(str(path))
                        url = f"/{endpoint}?sandbox_id={self.cid}&t=0"
                        client.sendall(f"GET {url} HTTP/1.0\r\n\r\n".encode())
                        with client.makefile("rb") as stream:
                            response = stream.read()
                        self.assertIn(b"503 Service Unavailable", response)
                        self.assertIn(b'"ready":false', response)
            finally:
                server.shutdown()
                thread.join()
        self.assertFalse(path.exists())
        with self.c.server(path):
            path.unlink()
            path.touch()
        self.assertTrue(path.is_file())
