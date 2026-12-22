"""Adversarial and functional tests for the hardened egress proxy (M1.4a / F10).

Loopback-only and unarmed: the resolver and dialer are injected, so no real
DNS, no real endpoints and no credentials are ever touched.
"""
import contextlib
import ipaddress
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from egress.egress_proxy import EgressConfigError, EgressProxy, is_forbidden_ip

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _teredo(server: str, client: str) -> str:
    """Build a Teredo IPv6 address embedding the given (server, client) IPv4s."""
    ip = ((0x20010000 << 96) | (int(ipaddress.IPv4Address(server)) << 64)
          | (~int(ipaddress.IPv4Address(client)) & 0xFFFFFFFF))
    return str(ipaddress.IPv6Address(ip))


class _EchoServer:
    """Minimal loopback TCP echo server used as tunnel transport in tests."""

    def __init__(self):
        self._listen = socket.socket()
        self._listen.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listen.bind(("127.0.0.1", 0))
        self._listen.listen(8)
        self.port = self._listen.getsockname()[1]
        self._stop = threading.Event()
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._listen.accept()
            except OSError:
                return
            threading.Thread(target=self._echo_conn, args=(conn,), daemon=True).start()

    @staticmethod
    def _echo_conn(conn):
        try:
            while True:
                data = conn.recv(65536)
                if not data:
                    break
                conn.sendall(data)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def stop(self):
        self._stop.set()
        # Unblock the thread parked in accept() so join() returns promptly.
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=1.0):
                pass
        except OSError:
            pass
        try:
            self._listen.close()
        except OSError:
            pass
        self._accept_thread.join(timeout=2.0)


class _FakeNet:
    """Injectable resolver + dialer: records dial attempts, tunnels to echo."""

    def __init__(self, ips, echo_port):
        self.ips = list(ips)
        self.echo_port = echo_port
        self.dials: list[tuple[str, int]] = []
        self.socks: list = []

    def resolver(self, host, port, *args, **kwargs):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 0, "", (ip, port)) for ip in self.ips]

    def dialer(self, ip, port):
        self.dials.append((ip, port))
        sock = socket.create_connection(("127.0.0.1", self.echo_port), timeout=3.0)
        self.socks.append(sock)
        return sock


def _raw_exchange(port: int, payload: bytes, timeout: float = 3.0) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(payload)
        with contextlib.suppress(OSError):  # the proxy may have answered and closed already
            sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


def _status(raw: bytes) -> int:
    return int(raw.split(b"\r\n", 1)[0].split()[1])


class IsForbiddenIpTests(unittest.TestCase):
    FORBIDDEN = (
        "::ffff:169.254.169.254", "::ffff:127.0.0.1", "::ffff:10.0.0.1",
        "169.254.169.254", "100.64.0.1", "100.127.255.255", "fe80::1",
        "127.0.0.1", "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.0.1",
        "0.0.0.0", "::", "::1", "224.0.0.1", "ff02::1", "240.0.0.1", "fc00::1",
        "2002:a9fe:a9fe::",  # 6to4 embedding 169.254.169.254
        _teredo("8.8.8.8", "169.254.169.254"),
        "not-an-ip", "", None, 12345, b"127.0.0.1",
    )
    ALLOWED = (
        "8.8.8.8", "1.1.1.1", "93.184.216.34", "100.128.0.0", "100.63.255.255",
        "2001:4860:4860::8888", "::ffff:8.8.8.8", "2002:0808:0808::",
        _teredo("8.8.4.4", "8.8.8.8"),
    )

    def test_forbidden_addresses(self):
        for value in self.FORBIDDEN:
            with self.subTest(value=value):
                self.assertTrue(is_forbidden_ip(value))

    def test_allowed_public_addresses(self):
        for value in self.ALLOWED:
            with self.subTest(value=value):
                self.assertFalse(is_forbidden_ip(value))

    def test_address_objects_accepted(self):
        self.assertTrue(is_forbidden_ip(ipaddress.IPv6Address("::ffff:10.0.0.1")))
        self.assertFalse(is_forbidden_ip(ipaddress.IPv4Address("8.8.8.8")))


class EgressConfigTests(unittest.TestCase):
    def test_disabled_by_default(self):
        svc = EgressProxy(allowlist=["example.com:443"])
        with self.assertRaises(EgressConfigError):
            svc.start()

    def test_empty_allowlist_fails_closed(self):
        svc = EgressProxy(allowlist=[], enabled=True)
        with self.assertRaises(EgressConfigError):
            svc.start()

    def test_invalid_entries_rejected(self):
        for entry in ("", "   ", "bad host!", "example.com:0", "example.com:70000",
                      "example.com:abc", "::1", "[::1", "example.com:443:443"):
            with self.subTest(entry=entry):
                with self.assertRaises(EgressConfigError):
                    EgressProxy(allowlist=[entry], enabled=True)

    def test_is_allowed_matching(self):
        svc = EgressProxy(allowlist=["Example.COM:443", "api.test"], enabled=True)
        self.assertTrue(svc.is_allowed("example.com", 443))
        self.assertFalse(svc.is_allowed("example.com", 8443))
        self.assertTrue(svc.is_allowed("api.test", 1))

    def test_invalid_numbers_rejected(self):
        for kwargs in ({"port": True}, {"port": float("nan")},
                       {"port": float("inf")}, {"connect_timeout_s": True},
                       {"connect_timeout_s": float("nan")},
                       {"connect_timeout_s": float("-inf")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(EgressConfigError):
                    EgressProxy(allowlist=["example.com:443"], enabled=True, **kwargs)


class ConnectRejectionTests(unittest.TestCase):
    """All rejects happen before any resolver/dialer contact (no real DNS)."""

    def setUp(self):
        self.svc = EgressProxy(allowlist=["example.com:443"], enabled=True)
        _, self.port = self.svc.start()

    def tearDown(self):
        self.svc.stop()

    def _get(self, request_line: bytes) -> bytes:
        return _raw_exchange(self.port, request_line + b"\r\n\r\n")

    def test_non_connect_methods_rejected(self):
        for line in (b"GET http://example.com/ HTTP/1.1", b"POST / HTTP/1.1",
                     b"HEAD / HTTP/1.1"):
            with self.subTest(line=line):
                raw = self._get(line)
                self.assertEqual(_status(raw), 405)
                self.assertIn(b"Allow: CONNECT", raw)

    def test_malformed_targets_and_allowlist_misses(self):
        cases = {
            b"CONNECT example.com:abc HTTP/1.1": 400,
            b"CONNECT example.com:0 HTTP/1.1": 400,
            b"CONNECT example.com:70000 HTTP/1.1": 400,
            b"CONNECT example.com HTTP/1.1": 400,
            b"CONNECT example.com: HTTP/1.1": 400,
            b"CONNECT example.com:443:443 HTTP/1.1": 400,
            b"CONNECT ::ffff:169.254.169.254:443 HTTP/1.1": 400,
            b"CONNECT [::1]443 HTTP/1.1": 400,
            b"CONNECT [not-ipv6]:443 HTTP/1.1": 400,
            b"CONNECT other.com:443 HTTP/1.1": 403,
            b"CONNECT example.com:8443 HTTP/1.1": 403,
            b"CONNECT [::1]:443 HTTP/1.1": 403,
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(_status(self._get(line)), expected)

    def test_malformed_request_lines_rejected(self):
        for line in (b"CONNECT", b"CONNECT a b c HTTP/1.1", b"GARBAGE",
                     b"CONNECT example.com:443 FOO"):
            with self.subTest(line=line):
                self.assertEqual(_status(self._get(line)), 400)

    def test_oversized_request_line_rejected(self):
        raw = _raw_exchange(self.port, b"CONNECT " + b"a" * 9000 + b" HTTP/1.1\r\n\r\n")
        self.assertEqual(_status(raw), 431)

    def test_oversized_header_rejected(self):
        raw = _raw_exchange(
            self.port,
            b"CONNECT example.com:443 HTTP/1.1\r\nX-Big: " + b"a" * 9000 + b"\r\n\r\n")
        self.assertEqual(_status(raw), 431)


class _InjectedProxyCase(unittest.TestCase):
    """Base for tests that need resolver/dialer injection (never real DNS)."""

    def setUp(self):
        self.echo = _EchoServer()
        self.net = _FakeNet(["93.184.216.34"], self.echo.port)
        self.svc = EgressProxy(
            allowlist=["api.test:443"], enabled=True,
            resolver=self.net.resolver, dialer=self.net.dialer)
        _, self.port = self.svc.start()

    def tearDown(self):
        self.svc.stop()
        self.echo.stop()

    def _connect(self, target: bytes = b"api.test:443") -> bytes:
        return _raw_exchange(
            self.port,
            b"CONNECT " + target + b" HTTP/1.1\r\nHost: api.test:443\r\n\r\n")


class RebindingTests(_InjectedProxyCase):
    def test_mixed_public_private_fails_closed(self):
        self.net.ips = ["93.184.216.34", "169.254.169.254"]
        self.assertEqual(_status(self._connect()), 403)
        self.assertEqual(self.net.dials, [])

    def test_private_only_fails_closed(self):
        self.net.ips = ["169.254.169.254"]
        self.assertEqual(_status(self._connect()), 403)
        self.assertEqual(self.net.dials, [])

    def test_mapped_v6_metadata_fails_closed(self):
        self.net.ips = ["::ffff:169.254.169.254"]
        self.assertEqual(_status(self._connect()), 403)
        self.assertEqual(self.net.dials, [])

    def test_empty_resolution_fails_closed(self):
        self.net.ips = []
        self.assertEqual(_status(self._connect()), 502)
        self.assertEqual(self.net.dials, [])

    def test_resolver_failure_fails_closed(self):
        def boom(host, port, *args, **kwargs):
            raise socket.gaierror("nxdomain")

        self.svc.resolver = boom
        self.assertEqual(_status(self._connect()), 502)
        self.assertEqual(self.net.dials, [])


class TunnelTests(_InjectedProxyCase):
    def test_tunnel_dials_validated_ip_directly(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
        try:
            sock.sendall(b"CONNECT api.test:443 HTTP/1.1\r\nHost: api.test:443\r\n\r\n")
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                self.assertTrue(chunk, "proxy closed before sending 200")
                buf += chunk
            self.assertTrue(buf.startswith(b"HTTP/1.1 200"), buf)
            sock.sendall(b"ping-")
            sock.settimeout(3.0)
            self.assertEqual(sock.recv(5), b"ping-")
        finally:
            sock.close()
        # The dial used the validated literal, never a second resolution.
        self.assertEqual(self.net.dials, [("93.184.216.34", 443)])

    def test_host_only_allowlist_entry_matches_any_port(self):
        svc = EgressProxy(allowlist=["api.test"], enabled=True,
                          resolver=self.net.resolver, dialer=self.net.dialer)
        _, port = svc.start()
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
            try:
                sock.sendall(b"CONNECT api.test:8443 HTTP/1.1\r\nHost: api.test:8443\r\n\r\n")
                buf = b""
                while b"\r\n\r\n" not in buf:
                    chunk = sock.recv(4096)
                    self.assertTrue(chunk, "proxy closed before sending 200")
                    buf += chunk
                self.assertTrue(buf.startswith(b"HTTP/1.1 200"), buf)
                sock.sendall(b"z")
                sock.settimeout(3.0)
                self.assertEqual(sock.recv(1), b"z")
            finally:
                sock.close()
        finally:
            svc.stop()
        self.assertIn(("93.184.216.34", 8443), self.net.dials)

    def test_upstream_closed_on_client_disconnect(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
        sock.sendall(b"CONNECT api.test:443 HTTP/1.1\r\nHost: api.test:443\r\n\r\n")
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            self.assertTrue(chunk, "proxy closed before sending 200")
            buf += chunk
        self.assertTrue(buf.startswith(b"HTTP/1.1 200"), buf)
        upstream = self.net.socks[-1]
        sock.close()
        deadline = time.monotonic() + 2.0
        while upstream.fileno() != -1 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(upstream.fileno(), -1)


class DefaultDialerTests(unittest.TestCase):
    """EGR-1 regression: family selection works for IPv4 and never leaks."""

    def test_family_selection_and_close_on_connect_error(self):
        import errno

        from egress import egress_proxy

        created: list = []

        class SpySocket(socket.socket):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        for ip, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
            with self.subTest(ip=ip):
                if family == socket.AF_INET6:
                    try:
                        probe = socket.socket(family, socket.SOCK_STREAM)
                    except OSError as exc:
                        if exc.errno in (errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT):
                            self.skipTest(f"IPv6 unavailable: {exc}")
                        raise
                    probe.close()

                created.clear()
                with mock.patch.object(egress_proxy.socket, "socket", SpySocket):
                    with self.assertRaises(OSError):
                        egress_proxy._default_dialer(ip, 1, 1.0)
                self.assertEqual(len(created), 1)
                self.assertEqual(created[0].family, family)
                self.assertEqual(created[0].fileno(), -1)  # closed on connect error


_RUNPY_HELP_SCRIPT = (
    "import runpy, sys\n"
    "for mod in ('egress.egress_proxy', 'mockllm.mock_llm'):\n"
    "    sys.argv = [mod, '--help']\n"
    "    try:\n"
    "        runpy.run_module(mod, run_name='__main__')\n"
    "    except SystemExit as exc:\n"
    "        if exc.code != 0:\n"
    "            raise\n"
)


class CliTests(unittest.TestCase):
    def test_runpy_entrypoints_exit_zero_without_warnings(self):
        # One interpreter for both `-m` paths; -W error turns any runpy
        # sys.modules warning (eager __init__ import regression) into a failure.
        proc = subprocess.run(
            [sys.executable, "-B", "-W", "error", "-c", _RUNPY_HELP_SCRIPT],
            cwd=REPO_ROOT, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())

    def test_egress_cli_refuses_to_start_disabled(self):
        import contextlib
        import io

        from egress.egress_proxy import main

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(["--allow", "example.com:443", "--no-enable"])
        self.assertEqual(code, 2)
        self.assertIn("disabled", err.getvalue())
