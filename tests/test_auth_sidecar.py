import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from gateway import auth_sidecar as proxy

REQUEST = b"POST /v1/chat/completions HTTP/1.1\r\nHost: local\r\n"
BODY = b"Content-Length: 2\r\n\r\n{}"


class SidecarTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.server = MagicMock()
        self.server.token_path = Path(directory.name) / "token"
        self.server.token_path.write_bytes(b"test.projected.jwt")
        self.conn = self.server.connect.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.getheader.side_effect = {"Content-Type": "text/event-stream"}.get
        self.response.chunked = True
        self.response.length = None

    def send(self, raw, chunks=(b"data: ok\n\n", b"")):
        self.response.read1.side_effect = chunks
        client = MagicMock()
        client.makefile.return_value = io.BytesIO(raw)
        output = io.BytesIO()
        client.sendall.side_effect = output.write
        proxy._Handler(client, ("127.0.0.1", 1), self.server)
        return output.getvalue()

    def test_isolation(self):
        for uid in (0, 10001):
            with patch.object(os, "geteuid", return_value=uid), self.assertRaises(PermissionError):
                proxy.AuthSidecar("gateway")
        with patch.object(os, "geteuid", return_value=10002), patch.object(os, "getuid", return_value=10002), \
                patch.object(proxy.socketserver.ThreadingTCPServer, "__init__", return_value=None) as init:
            proxy.AuthSidecar("gateway")
            init.assert_called_once_with(("127.0.0.1", 8080), proxy._Handler)

    def test_rebuild_and_rotate(self):
        raw = REQUEST + b"Authorization: fake\r\nX-Api-Key: hidden\r\nForwarded: other\r\n" + BODY
        output = self.send(raw + raw)
        self.assertIn(b"data: ok\n\n", output)
        self.assertNotIn(b"test.projected.jwt", output)
        self.conn.request.assert_called_once_with("POST", "/v1/chat/completions", b"{}", {
            "Authorization": "Bearer test.projected.jwt", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream", "Connection": "close"})
        self.server.token_path.write_bytes(b"new.projected.jwt")
        self.send(b"GET /v1/models HTTP/1.1\r\nHost: local\r\n\r\n")
        self.assertEqual(self.conn.request.call_args.args[3]["Authorization"], "Bearer new.projected.jwt")

    def test_bad_framing(self):
        for header in (b"Transfer-Encoding: chunked", b"content-length: 2", b"Host: other",
                       b" X: folded", b"Expect: 100-continue", b"Connection: content-length",
                       b"Authorization : fake", b"X: one\nX: two"):
            self.assertIn(b"400", self.send(REQUEST + header + b"\r\n" + BODY))
        for size in (b"02", b"+2", b"3", b"1048577", b"2,2"):
            self.assertIn(b"400", self.send(REQUEST + BODY.replace(b"2", size)))
        for path in (b"//v1/messages", b"http://other/v1/messages", b"/admin", b"/v1/messages?x"):
            self.assertIn(b"400", self.send(REQUEST.replace(b"/v1/chat/completions", path) + BODY))
        self.server.connect.assert_not_called()

    def test_no_leak_on_failures(self):
        self.server.token_path.write_bytes(b"bad.token.jwt\r\nX: fake")
        self.assertIn(b"502", self.send(REQUEST + BODY))
        self.server.connect.assert_not_called()
        self.server.token_path.write_bytes(b"test.projected.jwt")
        self.response.status = 307
        self.assertIn(b"502", self.send(REQUEST + BODY))
        self.server.connect.side_effect = OSError("test.projected.jwt")
        output = self.send(REQUEST + BODY)
        self.assertIn(b"502", output)
        self.assertNotIn(b"test.projected.jwt", output)

    def test_stream_before_eof_and_stop_on_reflection(self):
        output = io.BytesIO()

        def chunks():
            yield b"data: first\n\ntest.pro"
            self.assertIn(b"first", output.getvalue())
            yield b"jected.jwt"
            self.fail("continued after token reflection")

        self.response.read1.side_effect = chunks()
        proxy._relay(self.response, output, b"test.projected.jwt")
        self.assertNotIn(b"test.pro", output.getvalue())
        self.assertFalse(output.getvalue().endswith(b"0\r\n\r\n"))
