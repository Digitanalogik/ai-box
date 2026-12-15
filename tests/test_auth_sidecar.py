import http.client
import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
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
        self.response.headers = http.client.HTTPMessage()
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
        for uids in ((0, 0, 0), (10001,) * 3, (42, 42, 0), (42, 42, 10001),
                     (42, 42, 43), (43, 42, 42), (42, 43, 42)):
            with patch.object(os, "getresuid", return_value=uids), self.assertRaises(PermissionError):
                proxy.AuthSidecar("gateway")

    @patch.object(os, "getresuid", return_value=(42,) * 3)
    def test_configuration(self, _uids):
        with patch.object(proxy.socketserver.ThreadingTCPServer, "__init__", return_value=None) as init:
            for host in (None, 42, "", "  "):
                with self.assertRaises(ValueError):
                    proxy.AuthSidecar(host)
            for name in ("gateway_port", "port"):
                for value in (True, False, -1, 65536, 1.0, "80", None):
                    with self.assertRaises(ValueError):
                        proxy.AuthSidecar("gateway", **{name: value})
            with self.assertRaises(ValueError):
                proxy.AuthSidecar("gateway", gateway_port=0)
            proxy.AuthSidecar("gateway", gateway_port=65535)
            init.assert_called_once_with(("127.0.0.1", 8080), proxy._Handler)

    def test_invalid_upstream_framing(self):
        for status in (204, 205):
            self.response.status = status
            self.assertIn(b"502", self.send(REQUEST + BODY))
        self.response.status = 200
        self.response.chunked = False
        self.assertIn(b"502", self.send(REQUEST + BODY))
        self.response.length = 10
        for name in ("Content-Length", "Transfer-Encoding", "Content-Type", "Content-Encoding"):
            headers = self.response.headers = http.client.HTTPMessage()
            headers[name] = "one"
            headers[name.lower()] = "two"
            self.assertIn(b"502", self.send(REQUEST + BODY))
        self.response.read1.assert_not_called()

    @patch.object(os, "getresuid", return_value=(42,) * 3)
    def test_loopback_tcp(self, _uids):
        received = []

        class Gateway(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, self.headers.get_all("Authorization"), self.rfile.read(2)))
                self.send_response_only(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("X-Private", "test.projected.jwt")
                self.end_headers()
                self.wfile.write(b"a\r\ndata: ok\n\n\r\n0\r\n\r\n")

        with HTTPServer(("127.0.0.1", 0), Gateway) as upstream, proxy.AuthSidecar(
                "127.0.0.1", port=0, token_path=self.server.token_path) as sidecar:
            # Use plain TCP only for the test gateway. Both HTTP parsers use real sockets.
            sidecar.connect = lambda: http.client.HTTPConnection(*upstream.server_address, timeout=2)
            sidecar.timeout = upstream.timeout = 2
            with ThreadPoolExecutor(2) as pool:
                tasks = [pool.submit(server.handle_request) for server in (upstream, sidecar)]
                client = http.client.HTTPConnection(*sidecar.server_address, timeout=2)
                try:
                    client.request("POST", "/v1/messages", b"{}", {"Authorization": "placeholder"})
                    with client.getresponse() as response:
                        self.assertEqual(response.status, 200)
                        self.assertIsNone(response.getheader("X-Private"))
                        self.assertEqual(response.read(), b"data: ok\n\n")
                finally:
                    client.close()
                for task in tasks:
                    task.result()
        self.assertEqual(received, [("/v1/messages", ["Bearer test.projected.jwt"], b"{}")])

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
