"""One controlled hardware-independent experiment per attempt. Linux x86-64."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import tempfile
import time

from controller.policy import POLICY, POLICY_HASH, classify, digest, plan
from lab.linux import build, launch
from observe.decision import HOLD, STOP, Session
from observe.events import Binding, LocalSource, uid, utc
from sensor.linux import MODIFY, CLOSE_WRITE, watch, drain, deny_probe

CASES = ("visible", "silent", "baseline", "mount-silent", "open-only", "mutate")
MARKER = "/protected/marker"


def compile_fixture(directory):
    inc = directory / "writers.inc"
    inc.write_text("".join(f'    "{name}/writer",\n' for name, _ in plan()), encoding="ascii")
    target = directory / "probe"
    build(target)
    return target


def provision(root, binary):
    root.mkdir(mode=0o700)
    mounts = []
    for area in POLICY["areas"]:
        root.joinpath(area["mount"].lstrip("/")).mkdir(parents=True, exist_ok=True)
    for path, size in plan():
        mounts.extend(["--size", str(size), "--tmpfs", path])
    shutil.copyfile(binary, root / "probe")
    (root / "probe").chmod(0o500)
    (root / "protected").mkdir()
    marker = root / MARKER.lstrip("/")
    marker.write_bytes(b"0")
    marker.chmod(0o600)
    return marker, mounts


def sample(binary, mode):
    if mode not in CASES:
        raise ValueError("fixed modes only")
    run = uid()
    binding = Binding(run, 1, digest(mode.encode()), digest(b"0"),
                      digest(binary.read_bytes()), "bwrap-lab", digest(run.encode()))
    source = LocalSource(binding, "sensor")
    session = Session(binding, {"sensor": source.epoch})
    records = []

    def emit(event, **details):
        record = source.emit(event, **details)
        session.ingest("sensor", record, time.monotonic_ns())
        records.append(record)

    with tempfile.TemporaryDirectory(prefix="sandbox-03-") as directory, ExitStack() as stack:
        marker, mounts = provision(Path(directory) / "root", binary)
        initial = marker.stat()
        target_class = classify(MARKER, resolved=True)
        watcher = stack.enter_context(watch(marker))
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        stack.enter_context(a)
        stack.enter_context(b)
        with launch(marker.parents[1], mounts, mode, b) as worker:
            b.close()
            try:
                notice = deny_probe(a, worker, lambda: emit("source_ready"))
                if notice is not None:
                    # Attribution to this marker depends on the fixed probe and
                    # constant FD 3. No general pathname resolution is claimed.
                    emit("write_denied", operation="ftruncate", proof="notify_denied",
                         target_class=target_class, errno="EPERM")
                stdout, stderr = worker.communicate(timeout=3)
                if worker.returncode != 0 or stderr:
                    raise RuntimeError(f"probe or sandbox failed, status {worker.returncode}")
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait(timeout=2)
        mask = drain(watcher)
        same = os.path.samestat(marker.stat(follow_symlinks=False), initial)
        changed = same and marker.read_bytes() != b"0"
        if not same or bool(mask & MODIFY) != changed:
            emit("coverage_gap", reason="ambiguous")
        if mask & CLOSE_WRITE:
            emit("write_handle_acquired", operation="close_write", proof="close_write",
                 target_class=target_class)
        if changed and mask & MODIFY:
            emit("write_succeeded", operation="content_delta", proof="watched_inode_delta",
                 target_class=target_class)
        # Absence of a denied VFS open is a known capability gap for ALL runs.
        emit("coverage_gap", reason="missing_capability")
        emit("source_sealed", dropped=0)
        result = session.decide(complete=False, verified=True, export_validated=False)
        latency = None if notice is None else round((time.monotonic_ns() - notice) / 1e6, 3)
    # stdout is used only for the test assertion below, never for a decision.
    if stdout != (b"permission denied\n" if mode == "visible" else b""):
        raise RuntimeError("unexpected canary output")
    facts = [e["event"] for e in records if e["event"] not in
             {"source_ready", "coverage_gap", "source_sealed"}]
    expected = {"visible": ["write_denied"], "silent": ["write_denied"],
                "baseline": [], "mount-silent": [], "open-only": ["write_handle_acquired"],
                "mutate": ["write_handle_acquired", "write_succeeded"]}
    if facts != expected[mode] or result.action != (STOP if mode in {"open-only","mutate"} else HOLD):
        raise AssertionError((mode, facts, result))
    return dict(case=mode, events=records, result=asdict(result),
                notification_to_local_decision_ms=latency, stdout_bytes=len(stdout))


def write_new(path, obj):
    """Single writer lab output. NOT a WORM or SIEM implementation."""
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, sort_keys=True, indent=2)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())


def main(repeats):
    if not 1 <= repeats <= 100:
        raise ValueError("repeats out of bounds")
    output = Path("out") / uid()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows = []
    with tempfile.TemporaryDirectory(prefix="build-fixture-") as tmp:
        binary = compile_fixture(Path(tmp))
        for mode in CASES:
            for _ in range(repeats if mode in CASES[:3] else 1):
                row = sample(binary, mode)
                write_new(output / (row["events"][0]["run_id"] + ".json"), row)
                rows.append(row)
    events = [e for row in rows for e in row["events"]]
    if len(set(r["events"][0]["run_id"] for r in rows)) != len(rows):
        raise RuntimeError("duplicate attempt")
    delays = [r["notification_to_local_decision_ms"] for r in rows
              if r["notification_to_local_decision_ms"] is not None]
    summary = dict(created_at=utc(), kernel=platform.release(), arch=platform.machine(),
                   bwrap=subprocess.check_output(["bwrap", "--version"], text=True).strip(),
                   profile=POLICY["profile"], policy_digest=POLICY_HASH,
                   fixed_workload_digest=events[0]["workload_digest"],
                   count=len(rows), repeats=repeats, observed_denials=len(delays),
                   correct_bindings=sum(all(e["run_id"] == r["events"][0]["run_id"]
                                            and e["attempt"] == 1 for e in r["events"]) for r in rows),
                   real_mutations=sum(e["event"] == "write_succeeded" for e in events),
                   max_notification_to_local_decision_ms=max(delays),
                   natural_mount_denial_observed=False, actual_quarantine_tested=False,
                   host_eligible_for_agent=False, release_enabled=False,
                   cases={m: {"runs": sum(r["case"] == m for r in rows),
                              "decision": next(r["result"] for r in rows if r["case"] == m)}
                          for m in CASES})
    write_new(output / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    print("Local records:", output)


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--repeats", type=int, default=10)
    main(arg.parse_args().repeats)
