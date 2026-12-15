"""HTTPS-only Stage 2 gateway. Run with python3 -B -m gateway.stage2.

The trusted controller issues a Store key with the attested Pod IP as bind_ip,
then calls Bindings(store).register(...) before releasing the harness. Neither
the key nor a registration API is exposed to the Pod. Retire the binding with
store.revoke_sandbox(). Use a fresh sandbox_id and Pod UID on each launch.
"""
import contextlib
import http.client
import io
import ipaddress
import json
import os
import re
import signal
import socket
import ssl
import stat
import sys
import threading
import time
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from . import server, token_review
from .postgres_store import PostgresStore
from .store import Refused


_FIXED = {
    "GATEWAY_STORE": "gateway.postgres_store.PostgresStore",
    "GATEWAY_TOKEN_VERIFIER": "gateway.token_review.verify_token",
    "GATEWAY_AUDIENCE": "llm-gateway.agent-platform.svc",
    "GATEWAY_SERVICE_ACCOUNT": "system:serviceaccount:agent-sandboxes:sandbox",
    "GATEWAY_LOG_CONTENT": "0",
    "GATEWAY_EVIDENCE_BARRIER": "on",
    "PGSSLMODE": "verify-full",
}
_LIMITS = {
    "max_request_bytes": 1048576, "max_response_bytes": 4194304,
    "upstream_timeout_s": 120, "max_inflight_per_key": 2,
    "default_max_tokens": 1024, "max_tokens_cap": 4096,
}
# No conninfo, alternate hosts, query options, or embedded NUL. Require
# percent encoding of password delimiters to avoid libpq parser ambiguity.
_DSN = re.compile(
    r"postgres(?:ql)?://gateway:(?:[a-zA-Z0-9._~-]|%(?!00)[a-fA-F0-9]{2})+"
    r"@postgres\.agent-platform\.svc\.cluster\.local(?::5432)?/gateway"
)
_SPOOL_LIMIT = 256 * 1024 * 1024


def _configuration(env):
    for name, value in _FIXED.items():
        if env.get(name) != value:
            raise ValueError(name)
    if (not _DSN.fullmatch(env["DATABASE_URL"])
            or any(k.startswith("PG") and k not in ("PGSSLMODE", "PGSSLROOTCERT") for k in env)
            or env.get("SSLKEYLOGFILE") or env.get("SSL_CERT_DIR")):
        raise ValueError("unsafe connection settings")
    host, _, port = env["GATEWAY_LISTEN"].rpartition(":")
    if not re.fullmatch(r"[1-9][0-9]{0,4}", port) or int(port) > 65535:
        raise ValueError("GATEWAY_LISTEN")
    address = (str(ipaddress.IPv4Address(host)), int(port))
    paths = [env[name] for name in (
        "GATEWAY_CONFIG", "GATEWAY_TLS_CERT", "GATEWAY_TLS_KEY",
        "GATEWAY_AUDIT_LOG", "GATEWAY_BARRIER_SOCKET", "PGSSLROOTCERT")]
    if (len(set(paths)) != len(paths) or env["SSL_CERT_FILE"] != env["PGSSLROOTCERT"]
            or len(os.fsencode(env["GATEWAY_BARRIER_SOCKET"])) > 107
            or any(not p.startswith("/") or p.startswith("//") or str(Path(p)) != p
                   or ".." in Path(p).parts or not Path(p).name or not p.isprintable()
                   or p != p.strip() for p in paths)):
        raise ValueError("invalid gateway paths")
    upstream_tls = ssl.create_default_context(cafile=env["SSL_CERT_FILE"])
    upstream_tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(env["GATEWAY_TLS_CERT"], env["GATEWAY_TLS_KEY"], password=b"")

    cfg = server.load_config(env["GATEWAY_CONFIG"])
    limits = cfg["limits"]
    local = cfg["upstreams"]["local"]
    endpoint = re.fullmatch(r"https://([0-9.]+)/v1", local["base_url"])
    if (not endpoint or not any(ipaddress.IPv4Address(endpoint[1]) in ipaddress.ip_network(net)
                                for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
            or cfg != {"dlp_action": "block", "budget_mode": "hard", "data_classes": ["internal"],
                       "logical_models": {"coder": {"internal": ["local", "local-coder"]}},
                       "upstreams": {"local": {"provider": "local-openai", "base_url": local["base_url"]}},
                       "limits": limits}
            or limits.keys() != _LIMITS.keys()
            or any(type(v) is not int or not 1 <= v <= _LIMITS[k] for k, v in limits.items())
            or limits["default_max_tokens"] > limits["max_tokens_cap"]):
        raise ValueError("unsafe Stage 2 policy")
    return address, tls, cfg, upstream_tls


class Bindings:
    """Immutable controller registrations shared by all replicas.

    Use the store's parameterized SQL adapter and writer lock. The foreign
    key ties authorization, budget, cancellation and revocation to one row.
    """
    def __init__(self, store):
        self.store = store
        with store._tx() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS stage2_bindings(
                key TEXT PRIMARY KEY REFERENCES keys(key),
                sandbox_id TEXT UNIQUE NOT NULL, attempt BIGINT NOT NULL,
                pod_uid TEXT UNIQUE NOT NULL, pod_ip TEXT NOT NULL)""")

    def register(self, *, key, sandbox_id, attempt, pod_uid, pod_ip):
        pod = uuid.UUID(pod_uid)
        if (type(attempt) is not int or attempt < 1 or not sandbox_id.strip()
                or sandbox_id != sandbox_id.strip() or str(ipaddress.IPv4Address(pod_ip)) != pod_ip
                or str(pod) != pod_uid or not pod.int):
            raise ValueError("invalid binding")
        with self.store._tx() as db:
            result = db.execute("""
                INSERT INTO stage2_bindings(key, sandbox_id, attempt, pod_uid, pod_ip)
                SELECT key, sandbox_id, attempt, ?, bind_ip FROM keys
                WHERE key=? AND sandbox_id=? AND attempt=? AND bind_ip=? AND revoked IS NULL
                AND NOT EXISTS (SELECT 1 FROM stage2_bindings b JOIN keys k USING(key)
                                WHERE b.pod_ip=? AND k.revoked IS NULL)
            """, (pod_uid, key, sandbox_id, attempt, pod_ip, pod_ip))
            if result.rowcount != 1:
                raise ValueError("inactive or conflicting binding")

    def lookup(self, peer):
        rows = self.store._conn().execute("""
            SELECT k.*, b.pod_uid FROM stage2_bindings b JOIN keys k USING(key)
            WHERE b.pod_ip=? AND k.bind_ip=b.pod_ip AND k.revoked IS NULL
              AND k.sandbox_id=b.sandbox_id AND k.attempt=b.attempt LIMIT 2
        """, (peer,)).fetchall()
        if len(rows) != 1:
            return None
        row = dict(rows[0])
        row["models"] = json.loads(row["models"])
        if row["models"] != ["coder"] or row["data_class"] != "internal":
            return None
        return row


class _GuardedStore:
    """Make GatewayService cut live streams on lost revocation monitoring."""
    def __init__(self, store):
        self.store = store

    def __getattr__(self, name):
        return getattr(self.store, name)

    def revoked_among(self, keys):
        try:
            return self.store.revoked_among(keys)
        except Exception:
            # The shared watcher retries exceptions while continuing to
            # stream. Force its normal abort path for every affected call.
            return keys

    def is_revoked(self, key):
        try:
            return self.store.is_revoked(key)
        except Exception:
            # Preserve 503 inside the shared SSE handler's upstream try block.
            raise Refused(503, "store_unavailable", "") from None

    def finish(self, call_id, state, actual=None):
        try:
            return self.store.finish(call_id, state, actual)
        except Exception:
            # Keep cancellation failures on the shared denial/audit path.
            raise Refused(503, "store_unavailable", "") from None


class _RequestReader(io.RawIOBase):
    """Apply one deadline to every TLS read behind readline() and read()."""
    def __init__(self, connection, timeout):
        self.connection = connection
        self.deadline = time.monotonic() + timeout

    def readable(self):
        return True

    def readinto(self, buffer):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        self.connection.settimeout(remaining)
        return self.connection.recv_into(buffer)


class Stage2Gateway(server.GatewayService):
    def __init__(self, *, bindings, audience, account, spool, upstream_tls, **kwargs):
        super().__init__(**kwargs, store=_GuardedStore(bindings.store), log_content=False, barrier_enabled=True)
        self.bindings = bindings
        self.audience = audience
        self.account = account
        self.spool = spool
        self.upstream_tls = upstream_tls
        self._request = threading.local()

    def upstream_conn(self, base_url):
        url = urlsplit(base_url)
        if url.scheme != "https" or not url.hostname:
            raise ValueError("HTTPS upstream required")
        conn = http.client.HTTPSConnection(url.hostname, url.port,
                                           timeout=self.limits["upstream_timeout_s"],
                                           context=self.upstream_tls)
        return conn, url.path.rstrip("/")

    def confirmed_revocation(self):
        try:
            return self.store.is_revoked(self._request.key) is True
        except Exception:
            return False

    def audit(self, event, *, active_key=None):
        if event.get("decision") == "allow" and event.get("http.status") != 200:
            # send_response replaces provider errors and _deny records the 502.
            return
        # Never pass through paths, model/tool names, arbitrary hold strings,
        # parser diagnostics, exception text or credential material.
        record = {"ts": server.now_iso(), "source": "gateway", "event": event["event"]}
        for field in ("request_id", "attempt", "decision", "deny_reason", "http.status",
                      "request.bytes", "stream", "barrier_ms", "latency_ms",
                      "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens"):
            if field in event:
                record[field] = event[field]
        if "sandbox_id" in event:
            record["sandbox_sha256"] = server.sha16(event["sandbox_id"])
        # Once SSE headers are out, GatewayService audits directly without
        # calling _deny. A watcher abort alone does not establish revocation.
        if (record.get("deny_reason") == "key_revoked" and getattr(self._request, "committed", False)
                and not self.confirmed_revocation()):
            record.update({"deny_reason": "store_unavailable", "http.status": 503})
        line = json.dumps(record) + "\n"
        with self._lock:
            if self.spool.tell() + len(line) > _SPOOL_LIMIT:
                raise OSError("audit spool full")
            self.spool.write(line)
            self.spool.flush()
            self.audit_events.append(record)
            print(line, end="", flush=True)
            if record.get("decision") == "deny":
                self._request.denied = True

    def start(self, *args, **kwargs):
        raise RuntimeError("Stage 2 requires open_gateway()")

    def collector(self, path, timeout=0.5):
        with contextlib.closing(server._UnixHTTPConnection(self.barrier_socket, timeout=timeout)) as conn:
            conn.request("GET", path)
            with conn.getresponse() as response:
                body = response.read(4097)
                if response.status != 200 or len(body) > 4096 or response.length:
                    raise OSError("collector unavailable")
                try:
                    return server.strict_json_loads(body)
                except Refused:
                    raise OSError("invalid collector response") from None

    def check_health(self):
        with self._lock:
            if self.spool.tell() >= _SPOOL_LIMIT:
                raise OSError("audit spool full")
        if self.collector("/health").get("ok") is not True:
            raise OSError("collector unavailable")

    def authenticate(self, peer, token):
        row = self.bindings.lookup(peer)
        if not row:
            raise Refused(403, "inactive_binding", "")
        active = False
        failed = False

        def is_active(sandbox_id, attempt, pod_uid):
            nonlocal active, failed
            # verify_token suppresses callback exceptions. Preserve the
            # distinction between storage outage and rejected credentials.
            try:
                current = self.bindings.lookup(peer)
            except Exception:
                failed = True
                return False
            active = (current == row and (sandbox_id, attempt, pod_uid) ==
                      (row["sandbox_id"], row["attempt"], row["pod_uid"]))
            return active

        accepted = token_review.verify_token(
            token, audience=self.audience, service_account=self.account,
            sandbox_id=row["sandbox_id"], attempt=row["attempt"], pod_uid=row["pod_uid"],
            is_active=is_active)
        if failed:
            raise OSError("binding lookup failed")
        if accepted is not True or not active:
            raise Refused(401, "invalid_token", "")
        return row

    def _make_data_handler(self):
        svc = self

        class HTTPSHandler(super()._make_data_handler()):
            timeout = 5

            def handle(self):
                svc._request.committed = svc._request.denied = False
                self.rfile.close()
                self.rfile = io.BufferedReader(_RequestReader(self.connection, self.timeout))
                self.handle_one_request()  # No pipelining or shared request state.

            def _send_json(self, status, obj):
                self.local_response = True
                super()._send_json(status, obj)

            def send_response(self, code, message=None):
                # Provider errors can contain prompts or secrets.
                if code != 200 and not getattr(self, "local_response", False):
                    raise Refused(502, "upstream_error", "")
                self.connection.settimeout(self.timeout)
                super().send_response(code)

            def send_header(self, keyword, value):
                if keyword.lower() == "content-type":
                    value = "text/event-stream" if "text/event-stream" in value.lower() else "application/json"
                super().send_header(keyword, value)

            def end_headers(self):
                self.send_header("Connection", "close")
                svc._request.committed = True
                super().end_headers()

            def handle_expect_100(self):
                self.send_error(417)
                return False

            def send_error(self, code, message=None, explain=None):
                self._send_json(code, {"error": {"type": "invalid_request"}})

            def _deny(self, err, ctx):
                if err.code == "key_revoked" and not svc.confirmed_revocation():
                    err = Refused(503, "store_unavailable", "")
                super()._deny(Refused(err.status, err.code, "request denied"), ctx)

            def _parse_content_length(self):
                length = super()._parse_content_length()
                # Drain only small frames before auth to avoid losing an early
                # error to a TCP reset. Larger bodies require a verified peer.
                self.body = self._receive_body(length) if length <= 8192 else None
                return length

            def _receive_body(self, length):
                try:
                    return super()._read_exact(length)
                except TimeoutError:
                    raise Refused(408, "request_timeout", "") from None

            def _read_exact(self, length):
                body = self.body if self.body is not None else self._receive_body(length)
                # Once authenticated, consume even large frames before a
                # collector failure can trigger an early 503 and TCP reset.
                svc.check_health()
                return body

            def _auth(self, ctx):
                self.ctx = ctx
                auth = self.headers.get_all("Authorization", [])
                if (len(auth) != 1 or "x-api-key" in self.headers
                        or not auth[0].startswith("Bearer ")):
                    raise Refused(401, "invalid_token", "")
                row = svc.authenticate(self.client_address[0], auth[0][7:])
                svc._request.key = row["key"]
                ctx.update(sandbox_id=row["sandbox_id"], attempt=row["attempt"])
                if self.command == "GET":
                    svc.check_health()
                return row

            def _enforce_barrier_and_revocation(self, st, slot, call_id, t_req_ns, actual, ctx):
                # Stage 2 requires a matching attempt in the Collector reply,
                # in addition to the pre-first-byte checks for JSON and SSE.
                path = "/barrier?" + urlencode({"sandbox_id": st["sandbox_id"], "t": t_req_ns})
                start = time.monotonic()
                deadline = start + svc.barrier_timeout_s
                try:
                    while (remaining := deadline - time.monotonic()) > 0:
                        if slot["aborted"] or svc.store.is_revoked(st["key"]):
                            raise Refused(403, "key_revoked", "")
                        data = svc.collector(path, min(remaining, 2))
                        if data.get("quarantined") is True:
                            raise Refused(403, "sandbox_contained", "")
                        if (data.get("gap") is not False or data.get("quarantined") is not False
                                or type(data.get("attempt")) is not int or data["attempt"] != st["attempt"]
                                or data.get("hold") or time.monotonic() > deadline):
                            break
                        if data.get("ready") is True:
                            return  # GatewayService rechecks revocation immediately after this hook.
                        time.sleep(min(svc.barrier_poll_s, remaining))
                except Refused:
                    svc.store.finish(call_id, "cancelled", actual)
                    raise
                except Exception:
                    pass
                finally:
                    ctx["barrier_ms"] = int((time.monotonic() - start) * 1000)
                svc.store.finish(call_id, "cancelled", actual)
                raise Refused(503, "monitoring_unavailable", "")

            def _dispatch(self):
                try:
                    if "Transfer-Encoding" in self.headers or "Expect" in self.headers or self.headers.defects:
                        return self.send_error(400)
                    if self.command == "POST":
                        if self.path not in ("/v1/chat/completions", "/v1/messages"):
                            return self.send_error(404)
                        return super().do_POST()
                    if self.path == "/readyz":
                        stats = svc.store.stats()
                        if any(type(stats[k]) is not int or stats[k] < 0
                               for k in ("active_keys", "inflight", "unreconciled")):
                            raise OSError("store unavailable")
                        svc.check_health()
                        return self._send_json(200, {"ok": True})
                    if self.path != "/v1/models":
                        return self.send_error(404)
                    return super().do_GET()
                except Exception as exc:
                    if self.path.startswith("/v1/") and not svc._request.denied:
                        reason = "unavailable"
                        if isinstance(exc, Refused) and exc.code == "store_unavailable":
                            reason = exc.code
                        ctx = getattr(self, "ctx", {"event": "llm.request"})
                        with contextlib.suppress(Exception):
                            svc.audit({**ctx, "decision": "deny", "deny_reason": reason, "http.status": 503})
                    # Never append a second response to a committed stream.
                    if not svc._request.committed:
                        self._send_json(503, {"error": {"type": "unavailable"}})

            do_GET = do_POST = _dispatch

        return HTTPSHandler


class _HTTPS(ThreadingHTTPServer):
    daemon_threads = False  # server_close drains workers before store.close

    def __init__(self, address, tls, service):
        self.tls = tls
        self.service = service
        self._peers = {}
        self._peer_lock = threading.Lock()
        super().__init__(address, service._make_data_handler())

    def _release(self, peer):
        with self._peer_lock:
            self._peers[peer] -= 1
            if not self._peers[peer]:
                del self._peers[peer]

    def process_request(self, request, client_address):
        peer = client_address[0]
        with self._peer_lock:
            count = self._peers.get(peer, 0)
            if count >= 4 or sum(self._peers.values()) >= 32:
                return self.shutdown_request(request)
            self._peers[peer] = count + 1
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._release(peer)
            raise

    def finish_request(self, request, client_address):
        try:
            # Handshake in a bounded worker, never on the accept loop.
            request.settimeout(5)
            with self.tls.wrap_socket(request, server_side=True) as secure:
                super().finish_request(secure, client_address)
        finally:
            self._release(client_address[0])

    def handle_error(self, request, client_address):
        # No request lines, handshake diagnostics or backend tracebacks.
        pass


def _open_spool(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size >= _SPOOL_LIMIT:
            raise ValueError("invalid audit spool")
        os.fchmod(fd, 0o600)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextlib.contextmanager
def open_gateway():
    env = dict(os.environ)
    address, tls, cfg, upstream_tls = _configuration(env)
    with open(env["GATEWAY_AUDIT_LOG"], "a", encoding="ascii", opener=_open_spool) as spool, \
            contextlib.closing(PostgresStore(env["DATABASE_URL"])) as store:
        svc = Stage2Gateway(config=cfg, bindings=Bindings(store), spool=spool, upstream_tls=upstream_tls,
                            audience=env["GATEWAY_AUDIENCE"], account=env["GATEWAY_SERVICE_ACCOUNT"],
                            replica=socket.gethostname(), barrier_socket=env["GATEWAY_BARRIER_SOCKET"])
        store.sweep(svc.replica)
        # GatewayService.start would also start a plaintext data listener.
        watcher = threading.Thread(target=svc._revocation_watcher)
        watcher.start()
        try:
            with _HTTPS(address, tls, svc) as listener:
                yield listener
        finally:
            svc._stop_event.set()
            watcher.join()


def main():
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        with open_gateway() as listener:
            listener.timeout = 0.25
            while not stopping:
                listener.handle_request()
    except Exception:
        print('{"source":"gateway","event":"gateway.unavailable"}', file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
