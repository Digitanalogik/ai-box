"""Hardened optional build-stage egress proxy (M1.4a, closes F10).

A CONNECT-only HTTP proxy for sandbox build stages that need a narrow,
auditable path to approved endpoints:

  * Disabled by default (D8/S14) and fail closed: refuses to start unless it
    is explicitly enabled AND the ``(host, port)`` allowlist is non-empty.
  * F10 fix #1: ``is_forbidden_ip`` unwraps IPv4-mapped (``::ffff:...``),
    6to4 and Teredo embeddings, then rejects private, loopback, link-local,
    multicast, reserved, unspecified and CGNAT (100.64.0.0/10) addresses in
    both families. Unparseable input fails closed.
  * F10 fix #2: strict ``CONNECT host:port`` parsing never calls ``int()``
    on unvalidated text (regex-gated ASCII digits, range-checked 1..65535,
    bracket rules for IPv6 literals, HTTP 400 on anything malformed).
  * DNS-rebinding defense: every address returned by the resolver is checked
    and the first permitted literal is dialled directly -- never re-resolved.
  * Only CONNECT is accepted (405 otherwise); oversized request lines and
    headers are rejected with 431 before any upstream contact.

Standard library only. Unarmed: no credentials, no proxy authentication.
"""
import argparse
import ipaddress
import math
import os
import re
import select
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_REQUEST_LINE = 8192
MAX_HEADER_LINE = 8192
MAX_HEADER_TOTAL = 65536
MAX_TARGET_LEN = 512
CGNAT_V4 = ipaddress.IPv4Network("100.64.0.0/10")

_PORT_RX = re.compile(r"^[0-9]{1,5}$")
_LABEL_RX = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


class EgressConfigError(RuntimeError):
    """Raised when the proxy is asked to run in an unsafe configuration."""


class _Refused(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def _checked_number(value, name: str) -> float:
    """Reject bools and non-finite (NaN/Inf) numbers in service configuration."""
    if (type(value) is bool or not isinstance(value, (int, float))
            or not math.isfinite(float(value))):
        raise EgressConfigError(f"{name} must be a finite number")
    return float(value)


def is_forbidden_ip(ip) -> bool:
    """Return True when *ip* (str or address object) must never be dialled.

    Unwraps ``ipv4_mapped``, 6to4 and Teredo embeddings first (F10), then
    rejects private, loopback, link-local, multicast, reserved, unspecified
    and CGNAT (100.64.0.0/10) addresses for IPv4 and IPv6 alike.
    """
    addr = ip
    if not isinstance(addr, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        if not isinstance(addr, str) or not addr:
            return True
        try:
            addr = ipaddress.ip_address(addr)
        except ValueError:
            return True
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        return is_forbidden_ip(mapped)
    sixtofour = getattr(addr, "sixtofour", None)
    if sixtofour is not None:
        return is_forbidden_ip(sixtofour)
    teredo = getattr(addr, "teredo", None)
    if teredo is not None:
        return any(is_forbidden_ip(embedded) for embedded in teredo)
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or (addr.version == 4 and addr in CGNAT_V4)
    )


def _valid_host(host: str) -> bool:
    if not host or len(host) > 253:
        return False
    for cls in (ipaddress.IPv4Address, ipaddress.IPv6Address):
        try:
            cls(host)
            return True
        except ValueError:
            pass
    labels = host.split(".")
    if len(labels) > 128:
        return False
    return all(_LABEL_RX.match(label) for label in labels)


def _parse_port(port_s: str) -> int:
    if not _PORT_RX.match(port_s):
        raise _Refused(400, "bad_port")
    port = int(port_s)  # safe: at most five ASCII digits, never arbitrary text
    if port < 1 or port > 65535:
        raise _Refused(400, "bad_port")
    return port


def _parse_target(target: str) -> tuple[str, int]:
    """Strictly parse a CONNECT target; raise ``_Refused(400)`` when malformed."""
    if not target or len(target) > MAX_TARGET_LEN:
        raise _Refused(400, "bad_target")
    if any(ch in target for ch in " \t\r\n\\/@?#"):
        raise _Refused(400, "bad_target")
    if target.startswith("["):
        end = target.find("]")
        if end < 0 or not target[end + 1:].startswith(":"):
            raise _Refused(400, "bad_target")
        host = target[1:end]
        port_s = target[end + 2:]
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            raise _Refused(400, "bad_target") from None
    else:
        # Exactly one colon: rejects bare hosts, unbracketed IPv6 and extras.
        if target.count(":") != 1:
            raise _Refused(400, "bad_target")
        host, port_s = target.split(":", 1)
        if not _valid_host(host):
            raise _Refused(400, "bad_target")
    return host.lower(), _parse_port(port_s)


def _parse_allowlist(entries) -> frozenset:
    """Normalize ``HOST[:PORT]`` entries into a frozenset of (host, port|None)."""
    out: set[tuple[str, int | None]] = set()
    for entry in entries:
        if not isinstance(entry, str) or not entry.strip():
            raise EgressConfigError(f"invalid allowlist entry: {entry!r}")
        item = entry.strip()
        port_s = ""
        if item.startswith("["):
            end = item.find("]")
            if end < 0 or (end + 1 < len(item) and not item[end + 1:].startswith(":")):
                raise EgressConfigError(f"invalid bracketed allowlist entry: {item!r}")
            host = item[1:end]
            rest = item[end + 1:]
            try:
                ipaddress.IPv6Address(host)
            except ValueError:
                raise EgressConfigError(f"invalid allowlist entry: {item!r}") from None
            port_s = rest[1:] if rest else ""
        elif item.count(":") > 1:
            raise EgressConfigError(
                f"unbracketed IPv6 is not accepted in the allowlist: {item!r}")
        elif item.count(":") == 1:
            host, port_s = item.split(":", 1)
            if not _valid_host(host):
                raise EgressConfigError(f"invalid allowlist entry: {item!r}")
        else:
            host = item
            if not _valid_host(host):
                raise EgressConfigError(f"invalid allowlist entry: {item!r}")
        port = None
        if port_s:
            if not _PORT_RX.match(port_s):
                raise EgressConfigError(f"invalid allowlist port: {item!r}")
            port = int(port_s)
            if port < 1 or port > 65535:
                raise EgressConfigError(f"allowlist port out of range: {item!r}")
        out.add((host.lower(), port))
    return frozenset(out)


def _default_dialer(ip: str, port: int, timeout_s: float) -> socket.socket:
    family = (socket.AF_INET6 if ipaddress.ip_address(ip).version == 6
              else socket.AF_INET)
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout_s)
        sock.connect((ip, port))
    except BaseException:
        sock.close()
        raise
    sock.settimeout(None)
    return sock


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class _EgressHandler(BaseHTTPRequestHandler):
    """CONNECT-only handler with byte-exact, size-limited request parsing."""

    protocol_version = "HTTP/1.1"
    server_version = "egress-proxy/1.0"
    rbufsize = 0    # unbuffered: never read ahead of the header terminator
    timeout = 10.0  # bound header reads; tunnel sockets clear timeouts below

    def log_message(self, *args):
        pass

    def finish(self):
        rfile, wfile = self.rfile, self.wfile
        try:
            super().finish()
        finally:
            for stream in (wfile, rfile):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass

    def _read_line(self, limit: int):
        """Byte-exact line read; ``(line, oversized)``; ``(None, False)`` on EOF/timeout."""
        buf = bytearray()
        while True:
            try:
                ch = self.rfile.read(1)
            except OSError:
                return None, False
            if not ch:
                return (bytes(buf) if buf else None), False
            buf += ch
            if ch == b"\n":
                return bytes(buf), False
            if len(buf) > limit:
                return None, True

    def _reply(self, status: int, reason: str, extra_headers=()):
        body = reason.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            for name, value in extra_headers:
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
        except OSError:
            pass

    def handle_one_request(self):
        self.close_connection = True
        self.request_version = "HTTP/1.1"
        self.requestline = ""  # send_response()/log_request() read this attribute
        try:
            self._handle()
        except OSError:
            pass

    def _handle(self):
        line, oversized = self._read_line(MAX_REQUEST_LINE)
        if oversized:
            return self._reply(431, "Request line too large")
        if line is None:
            return
        words = line.decode("iso-8859-1", "replace").rstrip("\r\n").split(" ")
        if len(words) != 3 or not words[0] or not words[2].startswith("HTTP/"):
            return self._reply(400, "Malformed request line")
        method, target = words[0], words[1]

        total = 0
        while True:
            hline, oversized = self._read_line(MAX_HEADER_LINE)
            if oversized:
                return self._reply(431, "Request header field too large")
            if hline is None:
                return self._reply(400, "Truncated request headers")
            hline = hline.rstrip(b"\r\n")
            if not hline:
                break
            total += len(hline) + 2
            if total > MAX_HEADER_TOTAL:
                return self._reply(431, "Request headers too large")

        if method != "CONNECT":
            return self._reply(405, "Only CONNECT is accepted by this proxy",
                               (("Allow", "CONNECT"),))

        svc = self.server.egress_service
        if not svc.allow:
            return self._reply(403, "Egress allowlist is empty; failing closed")
        try:
            host, port = _parse_target(target)
        except _Refused as err:
            return self._reply(err.status, err.reason)
        if not svc.is_allowed(host, port):
            return self._reply(403, f"Target not in the egress allowlist: {host}:{port}")

        try:
            infos = svc.resolver(host, port, type=socket.SOCK_STREAM)
        except (OSError, ValueError):
            return self._reply(502, "DNS resolution failed")
        addrs: list[str] = []
        for info in infos or []:
            candidate = str(info[4][0])
            if candidate not in addrs:
                addrs.append(candidate)
        if not addrs:
            return self._reply(502, "DNS resolution returned no addresses")
        # Defeat DNS rebinding: verify EVERY resolved address, then dial the
        # validated literal directly (no second resolution on connect).
        if any(is_forbidden_ip(addr) for addr in addrs):
            return self._reply(403, "Resolved address is forbidden (SSRF guard)")
        try:
            upstream = svc.dialer(addrs[0], port)
        except (OSError, ValueError):
            return self._reply(502, "Upstream connection failed")

        try:
            self.send_response_only(200, "Connection established")
            self.end_headers()
            self.wfile.flush()
            self.connection.settimeout(None)
            upstream.settimeout(None)
            self._pump(self.connection, upstream)
        finally:
            try:
                upstream.close()
            except OSError:
                pass

    @staticmethod
    def _pump(client: socket.socket, upstream: socket.socket) -> None:
        socks = [client, upstream]
        try:
            while socks:
                readable, _, _ = select.select(socks, [], [])
                for src in readable:
                    data = src.recv(65536)
                    if not data:
                        for other in socks:
                            if other is not src:
                                try:
                                    other.shutdown(socket.SHUT_WR)
                                except OSError:
                                    pass
                        socks = []
                        break
                    dst = upstream if src is client else client
                    dst.sendall(data)
        except (OSError, ValueError):
            pass
        finally:
            for sock in (client, upstream):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class EgressProxy:
    """Embeddable CONNECT-only egress proxy instance (zero module-global state)."""

    def __init__(
        self,
        allowlist=(),
        *,
        enabled: bool = False,
        host: str = "127.0.0.1",
        port: int = 0,
        connect_timeout_s: float = 5.0,
        resolver=None,
        dialer=None,
    ):
        self.enabled = bool(enabled)
        self.host = host
        self.port = int(_checked_number(port, "port"))
        self.connect_timeout_s = _checked_number(connect_timeout_s, "connect_timeout_s")
        self.allow = _parse_allowlist(list(allowlist))
        self.resolver = resolver or socket.getaddrinfo
        self.dialer = dialer or (
            lambda ip, port: _default_dialer(ip, port, self.connect_timeout_s))
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def is_allowed(self, host: str, port: int) -> bool:
        return any(
            allow_host == host and (allow_port is None or allow_port == port)
            for allow_host, allow_port in self.allow
        )

    def start(self) -> tuple[str, int]:
        if not self.enabled:
            raise EgressConfigError(
                "egress proxy is disabled by default (D8/S14); enable it explicitly to run it")
        if not self.allow:
            raise EgressConfigError("refusing to start with an empty allowlist (fail closed)")
        if self._server is not None:
            raise EgressConfigError("egress proxy is already started")
        self._server = _QuietThreadingHTTPServer((self.host, self.port), _EgressHandler)
        self._server.egress_service = self
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()
        return self._server.server_address

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m egress.egress_proxy",
        description="Hardened optional CONNECT-only egress proxy (M1.4a, closes F10)")
    parser.add_argument("--listen", default=os.environ.get("EGRESS_LISTEN", "127.0.0.1:3128"),
                        help="listen address host:port (default: 127.0.0.1:3128)")
    parser.add_argument("--allow", action="append", default=[],
                        help="allowlisted HOST[:PORT] target (repeatable)")
    parser.add_argument("--enable", action=argparse.BooleanOptionalAction,
                        default=os.environ.get("EGRESS_ENABLE", "off").lower() == "on",
                        help="explicitly enable the proxy (default: disabled, D8/S14)")
    parser.add_argument("--connect-timeout-s", type=float, default=5.0)
    args = parser.parse_args(argv)

    host, port_s = args.listen.rsplit(":", 1)
    try:
        svc = EgressProxy(
            allowlist=args.allow,
            enabled=args.enable,
            host=host,
            port=int(port_s),
            connect_timeout_s=args.connect_timeout_s,
        )
        bound_host, bound_port = svc.start()
    except (EgressConfigError, ValueError) as err:
        print(f"egress-proxy: {err}", file=sys.stderr)
        return 2
    print(f"egress-proxy listening on {bound_host}:{bound_port} "
          f"allowlist={sorted(f'{h}:{p}' if p else h for h, p in svc.allow)}", flush=True)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        svc.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())