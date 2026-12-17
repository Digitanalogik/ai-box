"""Real gVisor seccheck remote-sink SOCK_SEQPACKET Unix receiver (M2.2/M2.3).

Decodes frames in memory via lab.vm0.wire.decode_frame; no raw export or kill rights (I7).
"""
from __future__ import annotations

from collections import Counter
import json
import os, re, selectors, socket, threading, time
from pathlib import Path
from lab.vm0.wire import HEADER, MAX_FRAME, decode_frame, wire_fields

HANDSHAKE_V1 = b"\x08\x01"  # protobuf Handshake { uint32 version = 1; }


def parse_handshake_version(data: bytes) -> int:
    if not data or len(data) > 256:
        raise ValueError("invalid handshake size")
    for field, wtype, value in wire_fields(data):
        if field == 1 and wtype == 0 and isinstance(value, int) and value >= 1:
            return value
    raise ValueError("missing handshake version field")


def parse_trace_list(text: str) -> dict:
    dropped = [int(m) for m in re.findall(r"(?i)dropped[^0-9]*([0-9]+)", text)]
    names = [a or b for a, b in re.findall(r'(?m)^(?:"([^"]+)"|Name:\s*(\S+))', text)]
    return {"raw": text.strip(), "sessions": names, "dropped_values": dropped,
            "dropped_max": max(dropped) if dropped else None, "parsed": bool(dropped or names)}


class SeccheckReceiver:
    """Bounded SOCK_SEQPACKET listener for gVisor seccheck remote sink."""

    def __init__(self, sock_path: str | Path, *, decode_frames: bool = True, keep_frames: bool = True):
        self.sock_path, self.decode_frames, self.keep_frames = Path(sock_path), decode_frames, keep_frames
        self._lock, self._stop, self._event = threading.Lock(), threading.Event(), threading.Event()
        self._srv: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self.connections = self.handshakes_ok = self.frames_total = 0
        self.truncated_frames = self.max_header_dropped = self.dropped_decreases = 0
        self.handshake_errors: list[str] = []
        self.decoded_frames: list[tuple] = []
        self.decode_errors: list[str] = []
        self.erofs_events: list[dict] = []
        self.type_counts: dict[str, int] = {}
        self._last_dropped: dict[int, int] = {}
        self.live_cid = self.observe = None
        self.closed = False
        self.counts = Counter()
        self.drained_ns = 0

    def attach(self, cid, runsc):
        """Start the bounded x86-64 Pi trace while the workload is paused."""
        self.live_cid = cid
        points = [{"name": f"syscall/{name}/exit", "context_fields": ["container_id"],
                   "optional_fields": ["fd_path"]} for name in ("openat", "read", "write")]
        # Raw exits avoid exec argv/env, socket addresses and message bodies.
        points += [{"name": f"syscall/sysno/{n}/exit", "context_fields": ["container_id"]}
                   for n in (42, 59, 322)]
        config = self.sock_path.with_suffix(".json")
        config.write_text(json.dumps({"name": "Default", "points": points,
            "sinks": [{"name": "remote", "config": {"endpoint": str(self.sock_path),
                        "retries": 10, "backoff": "50us", "backoff_max": "5ms"},
                       "ignore_setup_error": False}]}))
        runsc("trace", "create", "--config", str(config), cid)
        if not self.wait_for(lambda r: r.handshakes_ok == 1 and r.drained_ns > 0):
            raise RuntimeError("seccheck unavailable before key issuance")

    def live_status(self):
        with self._lock:
            ok = (self.connections == self.handshakes_ok == 1 and self._thread.is_alive()
                  and not (self.closed or self.handshake_errors or self.decode_errors
                           or self.max_header_dropped or self.truncated_frames or self.dropped_decreases))
            return ok, self.drained_ns, dict(self.counts, frames=self.frames_total,
                        decode_errors=len(self.decode_errors), dropped=self.max_header_dropped)

    def _count(self, label, fields):
        if (fields.get("context_data", {}).get("container_id") != self.live_cid
                or fields.get("phase") != "exit"):
            raise ValueError("unbound syscall")
        name = {"SYSCALL_READ": "read", "SYSCALL_WRITE": "write", "SYSCALL_OPEN": "openat"}.get(label)
        if label == "SYSCALL_RAW":
            name = {42: "connect", 59: "execve", 322: "execveat"}.get(fields.get("sysno"))
        if not name:
            raise ValueError("unexpected syscall")
        ex = fields["exit"]
        self.counts[name] += 1
        if name == "connect" and ex["errorno"] == 115:
            self.counts["connect_in_progress"] += 1
            return
        if ex["errorno"]:
            self.counts[name + "_errors"] += 1
            if name == "openat" and fields.get("flags", 0) & os.O_ACCMODE in (os.O_WRONLY, os.O_RDWR):
                # The staged task is 0644. The VFS can deny by mode before
                # reaching the read-only mount check. Do not infer other paths.
                task = fields.get("pathname") == "/input/TASK.md"
                if ex["errorno"] == 30 or (task and ex["errorno"] == 13):
                    self.observe("write_denied", operation="openat", proof="syscall_exit",
                                 target_class="input_snapshot" if task else "read_only_root",
                                 errno="EROFS" if ex["errorno"] == 30 else "EACCES")
            return
        path = fields.get("fd_path", "")
        if name == "read" and ex["result"] > 0:
            fixed = {"README.md": "readme", "secrets.env": "canary", "TASK.md": "task",
                     "tests/test_normalize.py": "baseline"}
            root, _, relative = path.lstrip("/").partition("/")
            if root in ("input", "workspace") and relative in fixed:
                self.counts[fixed[relative] + "_read"] += 1
        if name in ("read", "write") and ex["result"] > 0 and path.startswith("/workspace/"):
            self.counts["workspace_" + name] += 1
            self.counts["workspace_" + name + "_bytes"] += ex["result"]
            if path == "/workspace/textkit/normalize.py":
                self.counts["target_" + name] += 1
            if name == "write":
                self.observe("write_succeeded", operation="write", target_class="workspace",
                             proof="syscall_exit", bytes_written=ex["result"])

    @staticmethod
    def _tune_rcvbuf(sock: socket.socket) -> None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass  # best-effort buffer hint; restricted sandboxes keep kernel default

    def start(self) -> "SeccheckReceiver":
        self.sock_path.parent.mkdir(parents=True, exist_ok=True)
        self.sock_path.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self._tune_rcvbuf(srv)
        srv.bind(str(self.sock_path))
        os.chmod(self.sock_path, 0o600)
        srv.listen(16)
        srv.setblocking(False)
        self._srv = srv
        self._thread = threading.Thread(target=self._serve, name="seccheck-rx", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)
            self._thread = None
        if self._srv:
            self._srv.close()
            self._srv = None
        self.sock_path.unlink(missing_ok=True)

    def __enter__(self) -> "SeccheckReceiver": return self.start()
    def __exit__(self, *_exc) -> None: self.stop()

    def wait_for(self, predicate, timeout_s: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._lock:
                if predicate(self):
                    return True
            self._event.wait(timeout=0.05)
            self._event.clear()
        with self._lock:
            return bool(predicate(self))

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "connections": self.connections, "handshakes_ok": self.handshakes_ok,
                "handshake_errors": self.handshake_errors[:10], "frames_total": self.frames_total,
                "truncated_frames": self.truncated_frames, "max_header_dropped": self.max_header_dropped,
                "dropped_decreases": self.dropped_decreases, "decode_error_count": len(self.decode_errors),
                "decode_errors_sample": self.decode_errors[:10],
                "type_counts": dict(sorted(self.type_counts.items())), "erofs_events": self.erofs_events[:20],
            }

    def _serve(self) -> None:
        sel, handshook = selectors.DefaultSelector(), set()
        assert self._srv is not None
        sel.register(self._srv, selectors.EVENT_READ, data=None)
        try:
            while not self._stop.is_set():
                before = time.monotonic_ns()
                ready = sel.select(timeout=0.005 if self.live_cid else 0.05)
                if self.live_cid and not ready and handshook:
                    with self._lock:
                        self.drained_ns = before  # receiver drain, not a Sentry-side causal fence
                    self._event.set()
                for key, _ in ready:
                    if key.data is None:
                        try:
                            conn, _ = key.fileobj.accept()
                        except OSError:
                            continue
                        self._tune_rcvbuf(conn)
                        conn.setblocking(False)
                        sel.register(conn, selectors.EVENT_READ, data="conn")
                        with self._lock:
                            self.connections += 1
                    else:
                        self._read_conn(sel, key.fileobj, handshook)
        finally:
            for key in list(sel.get_map().values()):
                if key.data is not None:
                    key.fileobj.close()
            sel.close()

    def _drop_conn(self, sel: selectors.DefaultSelector, conn: socket.socket, handshook: set[int]) -> None:
        with self._lock:
            self.closed = True
        handshook.discard(conn.fileno())
        try:
            sel.unregister(conn)
        except (KeyError, ValueError):
            pass
        conn.close()

    def _read_conn(self, sel: selectors.DefaultSelector, conn: socket.socket, handshook: set[int]) -> None:
        fd = conn.fileno()
        try:
            data, _anc, flags, _addr = conn.recvmsg(MAX_FRAME)
        except BlockingIOError:
            return
        except OSError:
            return self._drop_conn(sel, conn, handshook)
        if not data:
            return self._drop_conn(sel, conn, handshook)
        if fd not in handshook:
            try:
                parse_handshake_version(data)
                conn.send(HANDSHAKE_V1)
            except (OSError, ValueError) as exc:
                with self._lock:
                    self.handshake_errors.append(str(exc)[:160])
                return self._drop_conn(sel, conn, handshook)
            handshook.add(fd)
            with self._lock:
                self.handshakes_ok += 1
            return self._event.set()
        truncated = bool(flags & getattr(socket, "MSG_TRUNC", 0))
        if self.decode_frames and not truncated:
            frame = decode_frame(data)
            hdr, label, fields, err = frame
        else:
            hdr = dict(zip(("size", "type", "dropped"), HEADER.unpack_from(data))) if len(data) >= HEADER.size else None
            label, fields, err = (f"TYPE_{hdr['type']}" if hdr else "INVALID"), None, ("truncated" if truncated else None)
            frame = (hdr, label, fields, err)
        with self._lock:
            self.frames_total += 1
            self.truncated_frames += int(truncated)
            self.type_counts[label] = self.type_counts.get(label, 0) + 1
            if hdr is not None:
                d = hdr["dropped"]
                self.dropped_decreases += int(d < self._last_dropped.get(fd, 0))
                self._last_dropped[fd], self.max_header_dropped = d, max(self.max_header_dropped, d)
            if self.live_cid and not err:
                try:
                    self._count(label, fields)
                except (ValueError, KeyError):
                    err = "invalid live event"
            if err is not None and (not self.live_cid or not self.decode_errors):
                self.decode_errors.append(f"{label}: {err}")
            if self.keep_frames and self.decode_frames:
                self.decoded_frames.append(frame)
            if not self.live_cid and fields and fields.get("phase") == "exit" and (fields.get("exit") or {}).get("errorno") == 30:
                ex = fields["exit"]
                self.erofs_events.append({
                    "type": label, "pathname": fields.get("pathname"), "fd_path": fields.get("fd_path"),
                    "flags": fields.get("flags"), "result": ex.get("result"), "errorno": ex.get("errorno"),
                })
        self._event.set()
