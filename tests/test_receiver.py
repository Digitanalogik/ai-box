"""Breakage and disk-error experiments for the trusted receiver (backlog 1.6)."""
import tempfile
import unittest
from pathlib import Path

from observe.decision import HOLD, READY
from observe.events import Binding, LocalSource, uid
from observe.queue import DurableQueue, QueueFull, SaveFailure
from observe.receiver import HEARTBEAT_BUDGET_NS, HostGate, TrustedReceiver, Watchdog

PATH = dict(target_class="read_only_root")
DENIAL = dict(**PATH, operation="ftruncate", proof="notify_denied", errno="EPERM")
GATES = dict(complete=True, verified=True, export_validated=True)


class FakeClock:
    def __init__(self, now=0):
        self.now = now

    def __call__(self):
        return self.now


def binding():
    return Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)


class Queue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "q.jsonl"

    def test_bounds_and_replay(self):
        with DurableQueue(self.path, max_entries=2) as queue:
            queue.append({"n": 1})
            queue.append({"n": 2})
            with self.assertRaises(QueueFull):
                queue.append({"n": 3})
        with DurableQueue(self.path) as queue:
            self.assertEqual(queue.replay(), [{"n": 1}, {"n": 2}])

    def test_byte_bound(self):
        with DurableQueue(self.path, max_bytes=7) as queue:
            with self.assertRaises(QueueFull):
                queue.append({"n": 1})

    def test_injected_save_failure(self):
        with DurableQueue(self.path, fail_appends=1) as queue:
            with self.assertRaises(SaveFailure):
                queue.append({"n": 1})
            queue.append({"n": 2})
        self.assertEqual(DurableQueue(self.path).open().committed, 1)

    def test_invalid_bounds_rejected(self):
        for kwargs in ({"max_entries": 0}, {"max_bytes": -1}, {"fail_appends": -1}):
            with self.assertRaises(ValueError):
                DurableQueue(self.path, **kwargs)
class Receiver(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "queue.jsonl"
        self.clock = FakeClock()
        self.b = binding()
        self.rx, self.src = self.fresh(self.path)
        self.rx.ingest("sensor", self.src.emit("source_ready"), 0)

    def fresh(self, path, **kwargs):
        kwargs.setdefault("clock", self.clock)
        source = LocalSource(self.b, "sensor")
        rx = TrustedReceiver(self.b, {"sensor": source.epoch}, path, **kwargs)
        return rx, source

    def send(self, name, **attrs):
        record = self.src.emit(name, **attrs)
        self.rx.ingest("sensor", record, self.clock.now)
        return record

    def test_clean_seal_reaches_ready(self):
        self.send("source_sealed", dropped=0)
        self.assertEqual(self.rx.seal(**GATES).action, READY)

    def test_peer_binding_before_normalization(self):
        foreign = LocalSource(self.b, "sensor")
        self.rx.ingest("sensor", foreign.emit("write_denied", **DENIAL), 0)
        self.assertEqual([e.reason for e in self.rx.health], ["ambiguous"])
        self.assertTrue(self.rx.gate.drained)
        self.assertEqual(self.rx.session.decide(**GATES).action, HOLD)
        self.assertEqual(self.rx.queue.committed, 1)  # only source_ready

    def test_wrong_channel_rejected(self):
        self.rx.ingest("network", self.src.emit("write_denied", **DENIAL), 0)
        self.assertEqual(self.rx.health[0].reason, "ambiguous")
        self.assertTrue(self.rx.gate.drained)

    def test_queue_full_locks_host(self):
        rx, src = self.fresh(self.dir / "full.jsonl", max_entries=1)
        rx.ingest("sensor", src.emit("source_ready"), 0)
        rx.ingest("sensor", src.emit("write_denied", **DENIAL), 0)
        self.assertEqual([e.reason for e in rx.health], ["queue_full"])
        self.assertTrue(rx.gate.drained)
        result = rx.session.decide(**GATES)
        self.assertEqual((result.action, result.drain_host), (HOLD, True))

    def test_save_failure_locks_host(self):
        rx, src = self.fresh(self.dir / "err.jsonl", fail_appends=1)
        rx.ingest("sensor", src.emit("source_ready"), 0)
        self.assertEqual([e.reason for e in rx.health], ["save_failure"])
        self.assertTrue(rx.gate.drained)

    def test_watchdog_silence_locks_host(self):
        self.send("source_sealed", dropped=0)
        self.clock.now = HEARTBEAT_BUDGET_NS + 1
        self.rx.heartbeat_check()
        self.assertEqual([e.reason for e in self.rx.health], ["heartbeat"])
        self.assertTrue(self.rx.gate.drained)

    def test_watchdog_loop_reports_once(self):
        clock = FakeClock(HEARTBEAT_BUDGET_NS + 1)
        watchdog = Watchdog(budget_ns=10, clock=clock)
        watchdog.register(["sensor", "network"], 0)
        breaches = []
        checks = 0

        def stop():
            nonlocal checks
            checks += 1
            return checks > 3

        self.assertEqual(watchdog.run(lambda c, t: breaches.append(c), stop),
                         ("network", "sensor"))
        self.assertEqual(sorted(breaches), ["network", "sensor"])

    def test_crash_recovery_truncates_torn_tail(self):
        self.send("write_denied", **DENIAL)
        self.send("source_sealed", dropped=0)
        self.rx.close()
        with self.path.open("ab") as handle:
            handle.write(b'{"event": "source_se')
        fresh = DurableQueue(self.path)
        stats = fresh.open()
        self.assertEqual(stats.committed, 3)
        self.assertGreater(stats.torn_bytes, 0)
        self.assertEqual(len(fresh.replay()), 3)

    def test_restart_over_damaged_tail_notes_lost(self):
        self.send("write_denied", **DENIAL)
        self.rx.close()
        with self.path.open("ab") as handle:
            handle.write(b'{"event": "source_se')
        rx, _ = self.fresh(self.path)
        self.assertEqual([e.reason for e in rx.health], ["lost"])
        self.assertTrue(rx.gate.drained)
        self.assertEqual(rx.session.decide(**GATES).action, HOLD)

    def test_seal_detects_queue_mismatch(self):
        # A restarted receiver over a queue that already holds earlier
        # records cannot vouch for them; export stays locked.
        self.send("write_denied", **DENIAL)
        self.rx.close()
        rx, src = self.fresh(self.path)
        rx.ingest("sensor", src.emit("source_ready"), 0)
        result = rx.seal(**GATES)
        self.assertEqual([e.reason for e in rx.health], ["lost"])
        self.assertEqual(result.action, HOLD)
        self.assertTrue(result.drain_host)

    def test_duplicate_delivery_stays_idempotent(self):
        record = self.send("write_denied", **DENIAL)
        self.rx.ingest("sensor", record, 0)
        self.assertEqual(self.rx.health, [])
        self.assertFalse(self.rx.session.decide().drain_host)
        # Unsealed decide() always adds the coverage gap (AS-090).
        self.assertEqual(self.rx.session.decide().rules, ("AS-001", "AS-090"))


class Gate(unittest.TestCase):
    def test_request_drain_resolve(self):
        gate = HostGate()
        self.assertTrue(gate.request("run-a"))
        self.assertFalse(gate.request("run-a"))
        gate.drain()
        self.assertFalse(gate.request("run-b"))
        self.assertEqual(gate.suspects(), ("run-a",))
        self.assertFalse(gate.resolve("b" * 64))  # run-a still open
        self.assertTrue(gate.account("run-a"))
        self.assertTrue(gate.resolve("b" * 64))
        self.assertFalse(gate.drained)
        self.assertTrue(gate.request("run-b"))

    def test_resolve_requires_evidence(self):
        gate = HostGate()
        gate.drain()
        for bad in (None, "", "x" * 63, "g" * 64, "0" * 63 + "z"):
            with self.assertRaises(ValueError):
                gate.resolve(bad)

    def test_resolve_without_drain_is_noop(self):
        gate = HostGate()
        self.assertFalse(gate.resolve("b" * 64))
        self.assertFalse(gate.drained)


if __name__ == "__main__":
    unittest.main()