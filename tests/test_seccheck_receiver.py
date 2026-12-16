"""Unmocked Tier-1 socket tests for sensor.gvisor.seccheck_receiver."""
from __future__ import annotations

from pathlib import Path
import socket
import tempfile
import unittest

from lab.vm0.wire import HEADER
from sensor.gvisor.seccheck_receiver import (
    HANDSHAKE_V1,
    SeccheckReceiver,
    parse_handshake_version,
    parse_trace_list,
)


def _varint(n: int) -> bytes:
    if n < 0:
        n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _fld_v(field: int, val: int) -> bytes:
    return _varint((field << 3) | 0) + _varint(val)


def _fld_b(field: int, raw: bytes) -> bytes:
    return _varint((field << 3) | 2) + _varint(len(raw)) + raw


def _ctx(cid: str, ts: int = 100) -> bytes:
    return _fld_v(1, ts) + _fld_v(2, 7) + _fld_v(3, 10) + _fld_b(6, cid.encode())


def _frame(mtype: int, payload: bytes, dropped: int = 0) -> bytes:
    return HEADER.pack(HEADER.size, mtype, dropped) + payload


class SeccheckReceiverTests(unittest.TestCase):
    def test_real_seqpacket_handshake_erofs_and_drops(self):
        cid = "a" * 64
        with tempfile.TemporaryDirectory() as td:
            sock_path = Path(td) / "sc.sock"
            with SeccheckReceiver(sock_path, decode_frames=True, keep_frames=True) as rx:
                cli = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
                try:
                    cli.connect(str(sock_path))
                    cli.send(HANDSHAKE_V1)
                    self.assertEqual(cli.recv(64), HANDSHAKE_V1)
                    # CONTAINER_START (type 1)
                    start = _fld_b(1, _ctx(cid, 100)) + _fld_b(2, cid.encode())
                    cli.send(_frame(1, start, dropped=0))
                    # SYSCALL_OPEN exit with EROFS (errno=30, type 7)
                    ex = _fld_v(1, -1) + _fld_v(2, 30)
                    op = (_fld_b(1, _ctx(cid, 200)) + _fld_b(2, ex) + _fld_v(3, 257)
                          + _fld_v(4, -100) + _fld_b(6, b"/ro/canary") + _fld_v(7, 1))
                    cli.send(_frame(7, op, dropped=0))
                    # Dropped counter increment + invalid short frame
                    cli.send(_frame(7, op, dropped=3))
                    cli.send(b"\x01\x02")
                finally:
                    cli.close()
                self.assertTrue(rx.wait_for(lambda r: r.frames_total >= 4, timeout_s=3.0))
                snap = rx.snapshot()
            self.assertEqual(snap["connections"], 1)
            self.assertEqual(snap["handshakes_ok"], 1)
            self.assertEqual(snap["frames_total"], 4)
            self.assertEqual(snap["max_header_dropped"], 3)
            self.assertEqual(snap["decode_error_count"], 1)
            self.assertEqual(len(snap["erofs_events"]), 2)
            self.assertEqual(snap["erofs_events"][0]["pathname"], "/ro/canary")
            self.assertEqual(snap["erofs_events"][0]["errorno"], 30)

    def test_live_trace_binds_container_and_reports_only_counts(self):
        cid = "c" * 64
        events = []
        with tempfile.TemporaryDirectory() as td:
            with SeccheckReceiver(Path(td) / "trace", keep_frames=False) as rx:
                rx.live_cid = cid
                rx.observe = lambda name, **details: events.append((name, details))
                with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
                    peer.connect(str(rx.sock_path))
                    peer.send(HANDSHAKE_V1)
                    self.assertEqual(peer.recv(16), HANDSHAKE_V1)
                    fields = (_fld_b(2, _fld_v(1, 23)) +
                              _fld_b(5, b"/workspace/textkit/normalize.py"))
                    for kind in (9, 34):
                        peer.send(_frame(kind, _fld_b(1, _ctx(cid)) + fields))
                    self.assertTrue(rx.wait_for(lambda r: r.frames_total == 2))
                    ok, _, counts = rx.live_status()
                    self.assertTrue(ok)
                    self.assertEqual((counts["target_read"], counts["workspace_write_bytes"]), (1, 23))
                    self.assertEqual(events, [("write_succeeded", dict(operation="write",
                        proof="syscall_exit", bytes_written=23, target_class="workspace"))])
                    peer.send(_frame(34, _fld_b(1, _ctx("b"*64)) + fields))
                    self.assertTrue(rx.wait_for(lambda r: r.frames_total == 3))
                    self.assertFalse(rx.live_status()[0])
                    self.assertEqual(len(events), 1)
                    self.assertFalse(rx.decoded_frames)

    def test_bad_handshake_rejected(self):
        with self.assertRaises(ValueError):
            parse_handshake_version(b"")
        with tempfile.TemporaryDirectory() as td:
            sock_path = Path(td) / "sc.sock"
            with SeccheckReceiver(sock_path) as rx:
                cli = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
                try:
                    cli.connect(str(sock_path))
                    cli.send(b"\xff\xff")
                    self.assertEqual(cli.recv(64), b"")
                finally:
                    cli.close()
                self.assertTrue(rx.wait_for(lambda r: len(r.handshake_errors) == 1, timeout_s=2.0))
                self.assertEqual(rx.snapshot()["handshakes_ok"], 0)

    def test_parse_trace_list(self):
        sample = 'SESSIONS (1)\n"Default"\n\tSink: "remote", dropped: 0\n'
        parsed = parse_trace_list(sample)
        self.assertTrue(parsed["parsed"])
        self.assertEqual(parsed["dropped_max"], 0)
        self.assertEqual(parsed["sessions"], ["Default"])


if __name__ == "__main__":
    unittest.main()
