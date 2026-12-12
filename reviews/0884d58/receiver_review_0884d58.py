"""Independent checks for agent-sandbox 0884d58. Run from a reviewed repository root.

    python3 -B /path/to/receiver_review_0884d58.py
    python3 -B /path/to/receiver_review_0884d58.py --lab
    python3 -B /path/to/receiver_review_0884d58.py --preflight

Default: synthetic inputs, no workloads. --lab: explicitly run the repository's
fixed 33-case Linux canary, isolated temporary queues, no source changes.
--preflight: diagnostic JSON with simulated subprocess results.
These checks assert desired behaviour. Failing checks reproduce review findings.
"""
import errno
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path.cwd()
if not all((ROOT / x).is_file() for x in (
        "observe/receiver.py", "lab/matrix.py", "policy/sandbox.json")):
    raise SystemExit("Run in the root of the reviewed agent-sandbox checkout.")
sys.path.insert(0, str(ROOT))

from observe.decision import HOLD, READY, STOP
from observe.events import Binding, LocalSource, uid, validate
from observe.queue import DurableQueue
from observe.receiver import HostGate, TrustedReceiver

OK = dict(complete=True, verified=True, export_validated=True)
MUTATION = dict(operation="content_delta", proof="watched_inode_delta",
                target_class="read_only_root")
HANDLE = dict(operation="close_write", proof="close_write",
              target_class="read_only_root")


def live_matrix():
    """Connect the existing fixed canary to the real receiver in this process."""
    from lab import matrix
    totals = dict(attempts=0, events=0, committed=0, denials=0, mutations=0,
                  correct_bindings=0, hold=0, stop=0, includes_gap=0,
                  require_drain=0, gate_drained=0, next_admitted=0,
                  drain_mismatch=0)
    with tempfile.TemporaryDirectory(prefix="receiver-review-") as tmp:
        base = Path(tmp)
        binary = matrix.compile_fixture(base)
        for mode in matrix.CASES:
            for _ in range(10 if mode in matrix.CASES[:3] else 1):
                # Each diagnostic trial must start on its own simulated host.
                gate = HostGate()
                with tempfile.TemporaryDirectory(dir=base) as run_dir:
                    receivers = []

                    def adapter(binding, channels):
                        # Only the lab's Session constructor is adapted. The
                        # receiver and its actual inner Session are unchanged.
                        if receivers or not gate.request(binding.run_id):
                            raise RuntimeError("Unexpected second session")
                        rx = TrustedReceiver(binding, channels,
                                             Path(run_dir) / "q.jsonl", gate=gate)
                        receivers.append((binding, rx))

                        class Bridge:
                            ingest = staticmethod(rx.ingest)
                            decide = staticmethod(rx.seal)

                        return Bridge()

                    try:
                        with patch.object(matrix, "Session", adapter):
                            result = matrix.sample(binary, mode)
                        binding, rx = receivers[0]
                        v, records = result["result"], result["events"]
                        totals["attempts"] += 1
                        totals["events"] += len(records)
                        totals["committed"] += rx.queue.committed
                        totals["denials"] += sum(e["event"] == "write_denied" for e in records)
                        totals["mutations"] += sum(e["event"] == "write_succeeded" for e in records)
                        totals["correct_bindings"] += all(
                            e["run_id"] == binding.run_id and e["attempt"] == binding.attempt
                            for e in records)
                        totals["hold"] += v["action"] == HOLD
                        totals["stop"] += v["action"] == STOP
                        totals["includes_gap"] += "AS-090" in v["rules"]
                        totals["require_drain"] += v["drain_host"]
                        totals["gate_drained"] += gate.drained
                        admitted = gate.request(uid())  # admission check only
                        totals["next_admitted"] += admitted
                        totals["drain_mismatch"] += v["drain_host"] and (admitted or not gate.drained)
                    finally:
                        for _, rx in receivers:
                            rx.close()
    print(json.dumps(totals, indent=2, sort_keys=True))
    expected = dict(attempts=33, events=122, denials=20, mutations=1, correct_bindings=33,
                    hold=31, stop=2, includes_gap=33, require_drain=33,
                    gate_drained=33, next_admitted=0, drain_mismatch=0)
    if any(totals[k] != v for k, v in expected.items()) or totals["committed"] != totals["events"]:
        raise SystemExit(1)


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="receiver-acceptance-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = 0

    def new(self, *, gate=None, **options):
        binding = Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "simulation", "4" * 64)
        gate = gate if gate is not None else HostGate()
        self.assertTrue(gate.request(binding.run_id))
        src = LocalSource(binding, "sensor")
        path = self.root / (binding.run_id + ".jsonl")
        rx = TrustedReceiver(binding, {"sensor": src.epoch}, path, gate=gate,
                             clock=lambda: self.now, budget_ns=10, **options)
        self.addCleanup(rx.close)
        ready = src.emit("source_ready")
        rx.ingest("sensor", ready)
        return rx, src, path, ready

    def finish(self, rx, src, dropped=0):
        rx.ingest("sensor", src.emit("source_sealed", dropped=dropped))
        return rx.seal(**OK)

    def check_gap(self, rx, result, action=HOLD, critical=None):
        expected = (action, True, True, True, False)
        actual = (result.action, "AS-090" in result.rules, result.drain_host,
                  rx.gate.drained, rx.gate.request(uid()))
        self.assertEqual(actual, expected, f"rules={result.rules} "
                         "(action, gap, drain_host, gate.drained, new work accepted)")
        if critical:
            self.assertIn(critical, result.rules)

    def test_control_clean(self):
        rx, src, _, _ = self.new()
        self.assertEqual(self.finish(rx, src).action, READY)
        self.assertFalse(rx.gate.drained)

    def test_control_protected_mutation(self):
        rx, src, _, _ = self.new()
        rx.ingest("sensor", src.emit("write_succeeded", **MUTATION))
        result = self.finish(rx, src)
        self.assertEqual(result.action, STOP)
        self.assertIn("AS-004", result.rules)

    def test_control_foreign_critical_record_is_not_a_stop(self):
        rx, src, _, _ = self.new(max_entries=1)
        foreign = LocalSource(src.binding, "sensor")
        rx.ingest("sensor", foreign.emit("write_succeeded", **MUTATION))
        self.check_gap(rx, rx.seal(**OK))
        self.assertEqual(rx.queue.committed, 1)

    def test_control_full_queue_without_critical_fact(self):
        rx, src, _, _ = self.new(max_entries=1)
        self.check_gap(rx, self.finish(rx, src))

    def test_control_polled_timeout(self):
        rx, src, _, _ = self.new()
        self.now = 11
        rx.heartbeat_check()
        self.check_gap(rx, self.finish(rx, src))

    def test_control_late_critical_fact(self):
        rx, src, _, _ = self.new()
        self.finish(rx, src)
        rx.ingest("sensor", src.emit("write_succeeded", **MUTATION))
        result = rx.seal(**OK)
        self.assertEqual(result.action, STOP)
        self.assertTrue({"AS-004", "AS-090"} <= set(result.rules))

    def test_R01_queue_full_and_mutation(self):
        rx, src, _, _ = self.new(max_entries=1)
        rx.ingest("sensor", src.emit("write_succeeded", **MUTATION))
        self.check_gap(rx, rx.seal(**OK), STOP, "AS-004")

    def test_R01_queue_full_and_write_handle(self):
        rx, src, _, _ = self.new(max_entries=1)
        rx.ingest("sensor", src.emit("write_handle_acquired", **HANDLE))
        self.check_gap(rx, rx.seal(**OK), STOP, "AS-005")

    def test_R01_io_error_and_mutation(self):
        rx, src, _, _ = self.new()
        critical = src.emit("write_succeeded", **MUTATION)
        with patch("observe.queue.os.fsync", side_effect=OSError(errno.EIO, "synthetic")):
            rx.ingest("sensor", critical)
        self.check_gap(rx, self.finish(rx, src), STOP, "AS-004")

    def test_R02_explicit_gap_closes_admission_immediately(self):
        rx, src, _, _ = self.new()
        rx.ingest("sensor", src.emit("coverage_gap", reason="lost"))
        self.assertEqual((rx.gate.drained, rx.gate.request(uid())), (True, False))

    def test_R02_dropped_at_seal(self):
        rx, src, _, _ = self.new()
        self.check_gap(rx, self.finish(rx, src, dropped=1))

    def test_R02_sequence_gap(self):
        rx, src, _, _ = self.new()
        src.emit("coverage_gap", reason="lost")  # simulate one skipped message
        self.check_gap(rx, self.finish(rx, src))

    def test_R02_missing_final_ack(self):
        rx, _, _, _ = self.new()
        self.check_gap(rx, rx.seal(**OK))

    def test_R02_missing_final_ack_is_sticky(self):
        rx, src, _, _ = self.new()
        self.assertEqual(rx.seal(**OK).action, HOLD)
        self.check_gap(rx, self.finish(rx, src))

    def test_R03_suspect_sibling_cannot_be_ready(self):
        gate = HostGate()
        a, _, _, _ = self.new(gate=gate)
        b, src, _, _ = self.new(gate=gate)
        a.ingest("sensor", {"source": "sensor"})  # fails peer binding
        self.assertTrue(gate.drained)
        self.assertIn(src.binding.run_id, gate.suspects())
        self.check_gap(b, self.finish(b, src))

    def test_R04_invalid_event_neither_accepted_nor_heartbeat(self):
        rx, src, _, _ = self.new()
        bad = dict(src.emit("source_sealed", dropped=0), unexpected="synthetic")
        self.now = 4
        rx.ingest("sensor", bad)
        self.assertEqual((rx.queue.committed, rx.accepted, rx.watchdog.beats.get("sensor"),
                          rx.gate.drained), (1, 1, 0, True))

    def test_R04_late_packet_does_not_erase_silence(self):
        rx, src, _, _ = self.new()
        self.now = 11  # budget 10, poller has not run yet
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        rx.heartbeat_check()
        self.check_gap(rx, rx.seal(**OK))

    def test_R05_identical_retry_is_free(self):
        rx, src, _, first = self.new(max_entries=2)
        rx.ingest("sensor", dict(first))
        before = (rx.accepted, rx.queue.committed)
        result = self.finish(rx, src)
        self.assertEqual((before, result.action, rx.gate.drained), ((1, 1), READY, False))

    def test_R06_changed_record_same_count_size_and_schema(self):
        rx, src, path, _ = self.new()
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        raw = path.read_bytes()
        rows = raw.splitlines(keepends=True)
        record = json.loads(rows[0])
        old_id = record["event_id"]
        new_id = ("a" if old_id[0] != "a" else "b") + old_id[1:]
        record["event_id"] = new_id
        validate(record)
        rows[0] = rows[0].replace(old_id.encode(), new_id.encode(), 1)
        changed = b"".join(rows)
        self.assertNotEqual(changed, raw)
        self.assertEqual(len(changed), len(raw))
        path.write_bytes(changed)  # temporary journal only
        self.check_gap(rx, rx.seal(**OK))

    def test_R06_valid_rows_out_of_order(self):
        rx, src, path, _ = self.new()
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        rows = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(reversed(rows)))
        self.check_gap(rx, rx.seal(**OK))

    def test_R07_complete_json_without_newline(self):
        path = self.root / "no-newline.jsonl"
        path.write_bytes(b'{"n":1}\n{"n":2}')
        q = DurableQueue(path)
        self.addCleanup(q.close)
        stats = q.open()
        content = path.read_bytes()
        self.assertGreaterEqual(stats.torn_bytes, 0, repr(content))
        self.assertNotIn(b"\x00", content)
        # Accept either explicit preservation or a signalled incomplete tail.
        self.assertTrue(stats.torn_bytes > 0 or stats.committed == 2)
        self.assertEqual(q.replay(), q.replay())

    def test_R07_recovery_io_failure_locks_host(self):
        rx, src, _, _ = self.new()
        rx.ingest("sensor", src.emit("source_sealed", dropped=0))
        result = None
        with patch("observe.queue.os.read", side_effect=OSError(errno.EIO, "synthetic")):
            try:
                result = rx.seal(**OK)
            except OSError:
                pass  # even on exception the shared gate must be closed
        self.assertTrue(rx.gate.drained, "I/O failure left admission open")
        self.assertFalse(rx.gate.request(uid()))
        if result is not None:
            self.assertEqual(result.action, HOLD)

    def test_R07_open_failure_locks_host(self):
        gate = HostGate()
        binding = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "4"*64)
        self.assertTrue(gate.request(binding.run_id))
        try:
            rx = TrustedReceiver(binding, {"sensor": uid()}, self.root, gate=gate)
        except OSError:
            pass  # self.root is a directory, not a queue file
        else:
            rx.close()
        self.assertTrue(gate.drained)
        self.assertFalse(gate.request(uid()))


class Preflight(unittest.TestCase):
    """No executable is run. Force the scaffold past the empty default pin."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe = Path(tmp.name) / "fixture"
        self.exe.write_bytes(b"synthetic fixture only")
        self.pin = {"version": "fixture",
                    "runsc_sha256": hashlib.sha256(self.exe.read_bytes()).hexdigest()}
        self.path = Path(tmp.name) / "pin.json"
        self.path.write_text(json.dumps(self.pin), encoding="utf-8")

    def test_control_valid_pin_missing_binary(self):
        from lab.gvisor import requirements
        calls = []
        ok, why = requirements(self.path, lambda name: calls.append(name))
        self.assertEqual(calls, ["runsc"])
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_control_valid_pin_wrong_digest(self):
        from lab.gvisor import requirements
        self.exe.write_bytes(b"different fixture")
        ok, why = requirements(self.path, lambda _: str(self.exe))
        self.assertFalse(ok)
        self.assertTrue(why)

    def test_control_matching_digest_still_blocks_launch(self):
        from lab.gvisor import launch, Blocked, requirements
        choose = lambda _: str(self.exe)
        self.assertTrue(requirements(self.path, choose)[0])
        with self.assertRaises(Blocked):
            launch(manifest_path=self.path, which=choose)


def preflight_diagnostic():
    """Report CLI contract behaviour with no real runsc and no executable fixture."""
    from contextlib import redirect_stdout, redirect_stderr
    import io
    import subprocess
    from types import SimpleNamespace
    from tools import runsc_preflight as pf

    fields = "|".join(pf.NEED["context"])
    lines = ["Name: " + pf.NEED["sink"]]
    lines += [f"Name: {point}, optional fields: [], context fields: [{fields}]"
              for point in pf.NEED["points"]]
    metadata = "\n".join(lines).encode()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        fixture = root / "fixture"
        fixture.write_bytes(b"fixture bytes")
        manifest = root / "pin.json"
        pin = {"version": "version-1",
               "runsc_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest()}
        manifest.write_text(json.dumps(pin), encoding="utf-8")

        def probe(case):
            output = root / case
            calls = []

            def fake(command, **kwargs):
                calls.append(command[-1])
                if case == "timeout":
                    raise subprocess.TimeoutExpired(command, timeout=10)
                if case == "exitfailure":
                    raise subprocess.CalledProcessError(1, command)
                if command[-1] == "--version":
                    version = b"version-2" if case == "wrongversion" else b"version-1"
                    return SimpleNamespace(stdout=version)
                data = {"duplicate": metadata + b"\n" + metadata, "badencoding": b"\xff",
                        "missingpoint": b""}.get(case, metadata)
                return SimpleNamespace(stdout=data)

            outcome = "ok"
            with (patch.object(pf.shutil, "which", lambda _: str(fixture)),
                  patch.object(pf.subprocess, "run", fake),
                  redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
                try:
                    pf.main(["--manifest", str(manifest), "--record-dir", str(output)])
                except SystemExit as exc:
                    outcome = "blocked" if str(exc).startswith("BLOCKED:") else "exit"
                except Exception as exc:
                    outcome = type(exc).__name__  # report the CLI failure as found
            rows = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("*.json")]
            return dict(case=case, commands=calls, outcome=outcome, records=[
                dict(status=r.get("status"), runtime_verified=r.get("runtime_verified"))
                for r in rows])

        cases = ("ok", "wrongversion", "missingpoint", "exitfailure",
                 "timeout", "duplicate", "badencoding")
        print(json.dumps([probe(c) for c in cases], indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--lab"]:
        live_matrix()
    elif sys.argv[1:] == ["--preflight"]:
        preflight_diagnostic()
    else:
        unittest.main(verbosity=2)
