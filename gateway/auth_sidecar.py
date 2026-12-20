"""Loopback HTTP/1.1 to a fixed HTTPS gateway. Run as python -m gateway.auth_sidecar.

Deploy with a separate non-root UID, private process namespace, no capabilities
and the projected volume mounted ONLY here. TCP loopback does not attest peers.
"""
import http.client
import os
import re
import socketserver
import ssl
import threading
from http import HTTPStatus

from .token_review import read_token

ROUTES = {b"GET /v1/models HTTP/1.1", b"POST /v1/chat/completions HTTP/1.1",
          b"POST /v1/messages HTTP/1.1"}


def _parse(stream):
    def line():
        raw = stream.readline(8193)
        if len(raw) > 8192 or not raw.endswith(b"\r\n"):
            raise ValueError
        return raw[:-2]

    request = line()
    if request not in ROUTES:
        raise ValueError
    method, path, _ = request.decode().split()
    headers = {}
    remaining = 32768
    while field := line():
        remaining -= len(field) + 2
        name, sep, value = field.partition(b":")
        name = name.lower()
        if (remaining < 0 or not sep or not re.fullmatch(rb"[a-z0-9-]+", name)
                or not re.fullmatch(rb"[ -~]*", value) or name in headers
                or name in (b"transfer-encoding", b"expect", b"upgrade", b"trailer",
                            b"content-encoding", b"proxy-connection")):
            raise ValueError
        headers[name] = value.strip()
    if (not headers.get(b"host") or
            headers.get(b"connection", b"close").lower() not in (b"close", b"keep-alive")):
        raise ValueError
    length = headers.get(b"content-length", b"0")
    if not re.fullmatch(rb"0|[1-9][0-9]{0,6}", length):
        raise ValueError
    size = int(length)
    if method == "GET":
        if size:
            raise ValueError
        return method, path, None
    if not 0 < size <= 1048576:
        raise ValueError
    body = stream.read(size)
    if len(body) != size:
        raise ValueError
    return method, path, body


def _relay(response, output, secret):
    # Hold only a potential token prefix across reads, never a whole SSE event.
    pending = b""
    while chunk := response.read1(16384):
        data = pending + chunk
        if secret in data:
            return
        start = data.find(secret[:1], max(0, len(data) - len(secret) + 1))
        while start >= 0 and not secret.startswith(data[start:]):
            start = data.find(secret[:1], start + 1)
        if start < 0:
            start = len(data)
        pending = data[start:]
        if start:
            output.write(b"%x\r\n" % start + data[:start] + b"\r\n")
    if response.length:
        return
    if pending:
        output.write(b"%x\r\n" % len(pending) + pending + b"\r\n")
    output.write(b"0\r\n\r\n")


class _Handler(socketserver.StreamRequestHandler):
    timeout = 10

    def handle(self):
        try:
            method, path, body = _parse(self.rfile)
        except (ValueError, OSError):
            self.wfile.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            return
        started = False
        conn = None
        try:
            token = read_token(self.server.token_path)
            conn = self.server.connect()
            conn.request(method, path, body, {
                "Authorization": "Bearer " + token, "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream", "Connection": "close"})
            with conn.getresponse() as response:
                status = HTTPStatus(response.status)
                for name in ("Content-Length", "Transfer-Encoding", "Content-Type", "Content-Encoding"):
                    if len(response.headers.get_all(name, [])) > 1:
                        raise ValueError
                if (status in (204, 205) or (not response.chunked and response.length is None)
                        or status < 200 or 300 <= status < 400 or response.getheader("Content-Encoding")
                        or (response.getheader("Transfer-Encoding") is not None and not response.chunked)
                        or (response.chunked and response.getheader("Content-Length") is not None)):
                    raise ValueError
                mime = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
                if mime not in ("application/json", "text/event-stream"):
                    raise ValueError
                started = True
                self.wfile.write((f"HTTP/1.1 {status.value} {status.phrase}\r\nContent-Type: {mime}\r\n"
                                  "Connection: close\r\nTransfer-Encoding: chunked\r\n\r\n").encode())
                _relay(response, self.wfile, token.encode())
        except Exception:
            if not started:
                self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        finally:
            if conn:
                conn.close()


class AuthSidecar(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, gateway_host, *, gateway_port=443, port=8080, agent_uid=10001,
                 token_path="/var/run/agent-identity/token", cafile=None):
        uids = os.getresuid() if hasattr(os, "getresuid") else (os.getuid(), os.geteuid())
        if (type(agent_uid) is not int or agent_uid <= 0 or len(set(uids)) != 1
                or uids[0] in (0, agent_uid)):
            raise PermissionError("dedicated non-root sidecar UID required")
        if not isinstance(gateway_host, str) or not gateway_host.strip():
            raise ValueError("gateway_host must be a non-empty string")
        if type(gateway_port) is not int or not 1 <= gateway_port <= 65535:
            raise ValueError("invalid gateway port")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("invalid listener port")
        self._slots = threading.BoundedSemaphore(32)
        self.token_path = token_path
        self.host = gateway_host
        self.port = gateway_port
        self.context = ssl.create_default_context(cafile=cafile)
        super().__init__(("127.0.0.1", port), _Handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def connect(self):
        return http.client.HTTPSConnection(self.host, self.port, context=self.context, timeout=60)

    def handle_error(self, request, client_address):
        # Never emit request data, credentials or upstream tracebacks.
        pass


if __name__ == "__main__":
    with AuthSidecar(os.environ["GATEWAY_HOST"], gateway_port=int(os.getenv("GATEWAY_PORT", "443")),
                     cafile=os.getenv("GATEWAY_CA")) as server:
        server.serve_forever()
