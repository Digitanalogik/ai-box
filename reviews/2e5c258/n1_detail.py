"""Detail of N1: full disk hits journal and persistent gate together. Run from repo root."""
import errno, json, os, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.getcwd())
from observe.events import Binding, LocalSource, uid
from observe.receiver import HostGate, TrustedReceiver

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    gate = HostGate.open_state(tmp / "host", create=True)
    b = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "d"*64)
    src = LocalSource(b, "sensor")
    gate.request(b.run_id)
    rx = TrustedReceiver(b, {"sensor": src.epoch}, tmp / "j.jsonl", gate=gate)
    rx.ingest("sensor", src.emit("source_ready"))
    critical = src.emit("write_succeeded", operation="content_delta",
                        proof="watched_inode_delta", target_class="read_only_root")
    out = {}
    with mock.patch("os.fsync", side_effect=OSError(errno.ENOSPC, "No space left on device")):
        try:
            rx.ingest("sensor", critical)
            out["escaped"] = None
        except OSError as exc:
            out["escaped"] = repr(exc)
    out["health_after_failure"] = [e.reason for e in rx.health]
    out["gate_drained_in_memory"] = gate.drained
    out["state_file_drained"] = json.loads((tmp / "host" / "host-state.json").read_text())["drained"]
    out["session_alarms"] = sorted(rx.session.alarms)
    out["accepted"] = rx.accepted
    out["journal_rows"] = len(rx.queue.replay())
    rx.ingest("sensor", critical)  # redelivery after the disk recovered
    out["session_alarms_after_redelivery"] = sorted(rx.session.alarms)
    out["journal_rows_after_redelivery"] = len(rx.queue.replay())
    res = rx.seal(complete=True)
    out["seal"] = [res.action, list(res.rules), res.drain_host]
    print(json.dumps(out, indent=1))
    rx.close(); gate.close()
