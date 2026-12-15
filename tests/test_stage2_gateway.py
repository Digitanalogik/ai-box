"""Stage 2 adapter tests. Real TLS, collector and Store transactions, no cluster."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import uuid

import yaml

from gateway import stage2, token_review
from gateway.store import SQLiteStore
from observe.collector import Collector
from observe.events import Binding, LocalSource, uid
from observe.wal import Journal


ROOT = Path(__file__).resolve().parents[1]
TOKEN = "short.synthetic.signature"
PROMPT = "private-test-message"
DSN = "postgresql://gateway:dummy%23pw@postgres.agent-platform.svc.cluster.local:5432/gateway"
MODELS = "/v1/models"
CHAT = "/v1/chat/completions"
PEER = "127.0.0.1"


def certificate(directory, name):
    ca, ca_key = directory / (name + ".crt"), directory / (name + ".key")
    cert, key = directory / "leaf.pem", directory / "leaf.key"
    csr, ext = directory / "leaf.csr", directory / "extensions"
    ext.write_text(f"subjectAltName=IP:{PEER}\nbasicConstraints=critical,CA:FALSE\n")
    req = ["openssl", "req", "-nodes", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]
    subprocess.run([*req, "-x509", "-days", "1", "-subj", "/CN=" + name,
                    "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign",
                    "-keyout", ca_key, "-out", ca], check=True, capture_output=True)
    subprocess.run([*req, "-subj", "/CN=localhost", "-keyout", key, "-out", csr],
                   check=True, capture_output=True)
    subprocess.run(["openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key,
                    "-CAcreateserial", "-days", "1", "-extfile", ext, "-out", cert],
                   check=True, capture_output=True)
    return ca, cert, key


def serve(case, listener):
    thread = threading.Thread(target=listener.serve_forever, args=(0.005,))
    thread.start()
    case.addCleanup(thread.join)
    case.addCleanup(listener.shutdown)


class RegistrationTests(unittest.TestCase):
    def test_registration_across_replicas(self):
        # Like test_postgres_store, use only a disposable PostgreSQL database.
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            dsn = os.getenv("M41_TEST_DSN")

            def replica():
                store = stage2.PostgresStore(dsn) if dsn else SQLiteStore(str(Path(tmp) / "db"))
                stack.callback(store.close)
                return stage2.Bindings(store)

            controller, gateway = replica(), replica()
            pod = str(uuid.uuid4())
            params = dict(task_id="test", data_class="internal", budget_tokens=50,
                          models=["coder"], rpm=1, bind_ip=PEER)
            first, second = uid(), uid()
            key = controller.store.issue_key(sandbox_id=first, **params)
            controller.register(key=key, sandbox_id=first, attempt=1, pod_ip=PEER, pod_uid=pod)
            self.assertEqual(gateway.lookup(PEER)["pod_uid"], pod)
            self.assertIsNone(gateway.lookup("127.0.0.2"))
            next_key = controller.store.issue_key(sandbox_id=second, **params)
            new = dict(key=next_key, sandbox_id=second, attempt=1, pod_ip=PEER, pod_uid=str(uuid.uuid4()))
            with self.assertRaises(ValueError):
                controller.register(**new)
            controller.store.revoke_sandbox(first, "finished")
            self.assertIsNone(gateway.lookup(PEER))
            controller.register(**new)
            self.assertEqual(gateway.lookup(PEER)["pod_uid"], new["pod_uid"])
            controller.store.revoke_sandbox(second, "finished")


class Stage2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, config, deployment = yaml.safe_load_all((ROOT / "k8s/30-gateway.yaml").read_text())
        cls.config = config["data"]["config.json"]
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        cls.env = {v["name"]: v.get("value") for v in container["env"]}
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        ca, cert, key = certificate(Path(tmp.name), "corporate")
        cls.env.update(DATABASE_URL=DSN, GATEWAY_TLS_CERT=str(cert), GATEWAY_TLS_KEY=str(key),
                       PGSSLROOTCERT=str(ca), SSL_CERT_FILE=str(ca))
        cls.context = ssl.create_default_context(cafile=str(ca))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.audit = self.directory / "audit.jsonl"
        self.config_path = self.directory / "config"
        self.config_path.write_text(self.config)
        self.env = dict(self.env, GATEWAY_CONFIG=str(self.config_path),
                        GATEWAY_AUDIT_LOG=str(self.audit),
                        GATEWAY_BARRIER_SOCKET=str(self.directory / "collector.sock"))

    def test_require_every_manifest_variable(self):
        self.assertEqual(stage2._configuration(self.env)[0], ("0.0.0.0", 8443))
        for name in self.env:
            for missing in (True, False):
                env = self.env.copy()
                if missing:
                    del env[name]
                else:
                    env[name] = ""
                with self.subTest(name=name, missing=missing), self.assertRaises((KeyError, ValueError, OSError)):
                    stage2._configuration(env)

    def test_reject_policy_or_transport_downgrade(self):
        for name, value in [
            ("GATEWAY_STORE", "gateway.store.SQLiteStore"), ("GATEWAY_TOKEN_VERIFIER", "other"),
            ("GATEWAY_EVIDENCE_BARRIER", "off"), ("GATEWAY_SERVICE_ACCOUNT", "other"),
            ("GATEWAY_AUDIENCE", "other"), ("GATEWAY_LISTEN", "http://127.0.0.1:8080"),
            ("GATEWAY_LISTEN", "0.0.0.0:0"), ("GATEWAY_LISTEN", "0.0.0.0:65536"),
            ("GATEWAY_AUDIT_LOG", "../log"), ("GATEWAY_BARRIER_SOCKET", "/run/../socket"),
            ("PGSSLMODE", "prefer"), ("PGHOSTADDR", "127.0.0.1"), ("SSLKEYLOGFILE", "/tmp/log"),
            ("SSL_CERT_DIR", "/etc/ssl/certs"),
            ("DATABASE_URL", DSN + "?sslmode=disable"), ("DATABASE_URL", DSN + "?hostaddr=127.0.0.1"),
            ("DATABASE_URL", DSN.replace("gateway:", "postgres:")), ("DATABASE_URL", "sqlite:///tmp/x"),
            *(("GATEWAY_LOG_CONTENT", value) for value in ("1", "00", "false", "0 "))]:
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                stage2._configuration(dict(self.env, **{name: value}))
        for old, new in (("block", "log"), ("hard", "soft"), ("https:", "http:"),
                         ("10.80.0.20", "8.8.8.8"), ("1024", "true"), ("4096", "0")):
            self.config_path.write_text(self.config.replace(old, new))
            with self.subTest(value=new), self.assertRaises(ValueError):
                stage2._configuration(self.env)

    def test_cli_fails_closed_without_echo(self):
        result = subprocess.run([sys.executable, "-B", "-m", "gateway.stage2"], cwd=ROOT,
                                env=dict(self.env, DATABASE_URL=TOKEN), capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(json.loads(result.stderr), {"source": "gateway", "event": "gateway.unavailable"})

    def start(self):
        self.stdout = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.addCleanup(lambda: self.assertEqual(self.stderr.getvalue(), ""))
        self.store = SQLiteStore(str(self.directory / "store"))
        self.addCleanup(self.store.close)
        self.enterContext(patch.dict(os.environ, self.env, clear=True))
        ctor = self.enterContext(patch.object(stage2, "PostgresStore", return_value=self.store))
        # Bind an OS-assigned ephemeral port without a free-port race.
        listener = stage2._HTTPS
        with patch.object(stage2, "_HTTPS", lambda addr, *args: listener((PEER, 0), *args)):
            self.listener = self.enterContext(stage2.open_gateway())
        ctor.assert_called_once_with(DSN)
        self.service = self.listener.service
        self.service.clock = lambda: 10
        self.service.barrier_timeout_s = 0.1
        self.address = self.listener.server_address
        self.sid = uid() * 2
        self.pod = str(uuid.uuid4())
        self.key = self.store.issue_key(sandbox_id=self.sid, task_id="test", attempt=2, bind_ip=PEER,
                                         data_class="internal", budget_tokens=20000, models=["coder"], rpm=60)
        self.registration = dict(sandbox_id=self.sid, attempt=2, pod_uid=self.pod, key=self.key, pod_ip=PEER)
        self.user = {"username": self.env["GATEWAY_SERVICE_ACCOUNT"], "extra": {token_review.POD_UID: [self.pod]}}
        self.status = {"authenticated": True, "audiences": [self.env["GATEWAY_AUDIENCE"]], "user": self.user}
        self.result = {"kind": "TokenReview", "apiVersion": token_review.VERSION, "status": self.status}
        self.review = self.enterContext(patch.object(token_review, "_review", return_value=self.result))
        self.journal = Journal(self.directory / "journal")
        self.addCleanup(self.journal.close)
        self.collector = Collector(self.journal, self.fail, clock=lambda: 11)
        binding = Binding(uid(), 2, *("a" * 64,) * 3, "simulation", self.sid)
        sensor = LocalSource(binding, "sensor")
        self.collector.register(binding, {"sensor": sensor.epoch})
        self.collector.ingest(self.sid, "sensor", sensor.emit("source_ready"))
        self.collector.advance(self.sid, 10)
        barrier = self.enterContext(self.collector.server(self.env["GATEWAY_BARRIER_SOCKET"]))
        serve(self, barrier)
        serve(self, self.listener)

    def request(self, path=MODELS, body=None, headers=None):
        with contextlib.closing(http.client.HTTPSConnection(*self.address, context=self.context, timeout=3)) as c:
            if headers is None:
                headers = {"Authorization": "Bearer " + TOKEN}
            c.request("GET" if body is None else "POST", path, body, headers)
            with c.getresponse() as r:
                return r.status, r.read()

    def test_tls_readiness_and_shutdown(self):
        self.start()
        self.assertEqual(self.listener.tls.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(self.request("/readyz", headers={})[0], 200)
        self.review.assert_not_called()
        with socket.create_connection(self.address, timeout=2) as raw:
            raw.sendall(b"GET /readyz HTTP/1.1\r\nHost: localhost\r\n\r\n")
            with contextlib.suppress(ConnectionResetError):
                self.assertEqual(raw.recv(10), b"")
        with patch.object(self.store, "stats", side_effect=TimeoutError(DSN)):
            self.assertEqual(self.request("/readyz")[0], 503)
        with patch.object(stage2, "_SPOOL_LIMIT", 0):
            self.assertEqual(self.request("/readyz")[0], 503)
        self.journal.failed = True
        self.assertEqual(self.request("/readyz")[0], 503)
        self.journal.failed = False
        os.unlink(self.service.barrier_socket)
        self.assertEqual(self.request("/readyz")[0], 503)
        self.doCleanups()
        self.assertTrue(self.service.spool.closed)
        self.assertEqual(self.listener.fileno(), -1)
        self.assertTrue(self.service._stop_event.is_set())
        self.assertEqual(self.stderr.getvalue(), "")

    def test_upstream_only_trusts_configured_ca(self):
        self.start()
        url = f"https://{PEER}:{self.address[1]}/v1"
        self.assertEqual(self.service.upstream_tls.minimum_version, ssl.TLSVersion.TLSv1_2)
        with self.assertRaises(ValueError):
            self.service.upstream_conn(url.replace("https:", "http:"))
        conn, path = self.service.upstream_conn(url)
        with contextlib.closing(conn):
            self.assertEqual(path, "/v1")
            conn.connect()

        ca, cert, key = certificate(self.directory, "foreign")
        digest = subprocess.check_output(["openssl", "x509", "-hash", "-noout", "-in", ca]).decode().strip()
        (self.directory / (digest + ".0")).write_bytes(ca.read_bytes())
        foreign = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        foreign.load_cert_chain(cert, key)
        self.listener.tls = foreign
        with patch.dict(os.environ, SSL_CERT_DIR=str(self.directory)):
            # Control: OpenSSL's ambient trust now accepts this same leaf.
            with contextlib.closing(http.client.HTTPSConnection(*self.address, timeout=2,
                                                                context=ssl.create_default_context())) as c:
                c.connect()
            conn, _ = self.service.upstream_conn(url)
            with contextlib.closing(conn), self.assertRaises(ssl.SSLCertVerificationError):
                conn.connect()

    def test_peer_quota_leaves_readiness_and_sibling_available(self):
        self.start()
        self.service.bindings.register(**self.registration)

        def connect():
            raw = socket.create_connection(self.address, timeout=2, source_address=("127.0.0.2", 0))
            return self.context.wrap_socket(raw, server_hostname=PEER)

        with contextlib.ExitStack() as held:
            for _ in range(4):
                held.enter_context(connect()).sendall(b"GET /v1/models HTTP/1.1\r\n")
            with self.assertRaises((ssl.SSLError, ConnectionError)):
                held.enter_context(connect())
            self.assertEqual(self.request("/readyz", headers={})[0], 200)
            self.assertEqual(self.request()[0], 200)
        self.doCleanups()
        self.assertEqual(self.listener._peers, {})

    def test_total_read_deadline_and_bounded_unauthenticated_drain(self):
        self.start()
        self.listener.RequestHandlerClass.timeout = 0.15
        prefix = b"POST /v1/chat/completions HTTP/1.1\r\nHost: local\r\nContent-Length: "
        with self.context.wrap_socket(socket.create_connection(self.address, timeout=2),
                                      server_hostname=PEER) as client:
            client.sendall(prefix + b"1048576\r\n\r\n")
            self.assertIn(b" 401 ", client.recv(256))
        for partial in (prefix, prefix + b"500\r\n\r\n"):
            with self.context.wrap_socket(socket.create_connection(self.address, timeout=2),
                                          server_hostname=PEER) as client:
                client.settimeout(0.025)
                client.sendall(partial)
                start = time.monotonic()
                for _ in range(20):
                    try:
                        client.sendall(b"1")
                        self.assertNotIn(b" 200 ", client.recv(128))
                        break
                    except TimeoutError:
                        continue
                    except (ConnectionError, ssl.SSLError):
                        break
                else:
                    self.fail("connection survived continuous trickle")
                self.assertLess(time.monotonic() - start, 0.45)
        self.review.assert_not_called()

    def test_refuse_unsafe_spool_and_plaintext_start(self):
        self.audit.symlink_to(self.config_path)
        with patch.dict(os.environ, self.env, clear=True), self.assertRaises(OSError):
            with stage2.open_gateway():
                self.fail("unsafe audit path")
        self.audit.unlink()
        self.start()
        with self.assertRaises(RuntimeError):
            self.service.start()
        for path in ("/healthz", "/admin/keys", "/metrics"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/other/chat/completions", "")[0], 404)

    def test_controller_binding_and_fresh_review(self):
        self.start()
        self.assertEqual(self.request()[0], 403)
        self.review.assert_not_called()
        for change in (dict(attempt=1), dict(attempt=True), dict(pod_ip="127.0.0.2"), dict(sandbox_id="other")):
            with self.assertRaises(ValueError):
                self.service.bindings.register(**dict(self.registration, **change))
        self.service.bindings.register(**self.registration)
        for headers in ({}, {"x-api-key": self.key}, {"Authorization": "Bearer " + self.key},
                        {"Authorization": "Bearer " + TOKEN, "authorization": "Bearer " + TOKEN}):
            self.assertEqual(self.request(headers=headers)[0], 401)
        self.review.assert_not_called()
        self.assertEqual(self.request()[0], 200)
        self.review.assert_called_once_with({"token": TOKEN, "audiences": self.status["audiences"]})
        for changes in (dict(authenticated=False), dict(authenticated=1), dict(audiences=["wrong"]),
                        dict(user=dict(self.user, username="wrong")),
                        dict(user=dict(self.user, extra={token_review.POD_UID: ["wrong"]}))):
            with patch.dict(self.status, changes):
                self.assertEqual(self.request()[0], 401)
        self.review.side_effect = TimeoutError(TOKEN)
        self.assertEqual(self.request()[0], 401)
        self.review.side_effect = lambda spec: self.store.revoke_sandbox(self.sid, TOKEN) and self.result
        self.assertEqual(self.request()[0], 401)
        self.assertEqual(self.request()[0], 403)

    def test_store_and_barrier_fail_closed(self):
        self.start()
        self.service.bindings.register(**self.registration)
        row = self.service.bindings.lookup(PEER)
        for failures in ([OSError(DSN)], [row, TimeoutError(DSN)]):
            with patch.object(self.service.bindings, "lookup", side_effect=failures):
                self.assertEqual(self.request(CHAT, b"{}")[0], 503)
        with patch.object(self.store, "reserve", side_effect=OSError(TOKEN)):
            self.assertEqual(self.request(CHAT, self.body().ljust(65536))[0], 503)
        os.unlink(self.service.barrier_socket)
        self.assertEqual(self.request(CHAT, self.body().ljust(65536))[0], 503)
        self.assertEqual(self.store.list_calls(self.sid), [])
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual([r["http.status"] for r in records], [503] * 4)
        self.assertNotIn(TOKEN, self.audit.read_text())
        self.assertNotIn(DSN, self.audit.read_text())

    def test_outage_during_cancellation_preserves_audit(self):
        self.start()
        self.service.bindings.register(**self.registration)
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "application/json"
        response.read.return_value = b"{}"
        with patch.object(self.service, "upstream_conn", return_value=(conn, "/v1")), \
                patch.object(self.store, "is_revoked", side_effect=OSError(DSN)), \
                patch.object(self.store, "finish", side_effect=OSError(TOKEN)):
            self.assertEqual(self.request(CHAT, self.body())[0], 503)
        # Simulate a revoke indication followed by a failed confirmation.
        with patch.object(self.service, "upstream_conn", return_value=(conn, "/v1")), \
                patch.object(self.store, "is_revoked", side_effect=[True, OSError(DSN)]):
            self.assertEqual(self.request(CHAT, self.body())[0], 503)
        with patch.object(self.service, "upstream_conn", return_value=(conn, "/v1")), \
                patch.object(self.store, "is_revoked", return_value=True):
            self.assertEqual(self.request(CHAT, self.body())[0], 403)
        spool = self.audit.read_text()
        self.assertEqual(spool, self.stdout.getvalue())
        records = [json.loads(line) for line in spool.splitlines()]
        self.assertEqual(len(records), 3)
        self.assertEqual(records[-1]["deny_reason"], "key_revoked")
        for r in records[:2]:
            self.assertEqual((r["decision"], r["http.status"], r["deny_reason"]),
                             ("deny", 503, "store_unavailable"))
        for secret in (DSN, PROMPT, TOKEN, self.key):
            self.assertNotIn(secret, spool)

    def body(self, **fields):
        return json.dumps(dict(model="coder", messages=[{"role": "user", "content": PROMPT}], **fields))

    def test_json_and_sse_barrier_and_budget(self):
        self.start()
        self.service.bindings.register(**self.registration)
        for stream in (False, True):
            with self.subTest(stream=stream), patch.object(self.service, "upstream_conn") as upstream:
                conn = Mock()
                upstream.return_value = conn, "/v1"
                response = conn.getresponse.return_value
                response.status = 200
                response.getheader.return_value = "text/event-stream" if stream else "application/json"
                usage = b'{"usage":{"prompt_tokens":3,"completion_tokens":2}}'
                answer = b"data: " + usage + b"\n\ndata: [DONE]\n\n" if stream else usage
                response.read.return_value = answer
                for attempt in (1, 2):
                    response.read1.side_effect = [answer, b""]
                    original = self.collector.evidence
                    with patch.object(self.collector, "evidence",
                                      lambda sid, t: dict(original(sid, t), attempt=attempt)):
                        status, data = self.request(CHAT, self.body(stream=stream))
                    if attempt == 1:
                        self.assertEqual(status, 503)
                        self.assertNotIn(usage, data)
                    else:
                        self.assertEqual((status, data), (200, answer))
                    self.assertNotIn(TOKEN, str(conn.request.call_args))
                self.assertEqual(self.store.usage(self.key)["inflight"], 0)
        self.assertEqual(self.store.usage(self.key)["requests"], 2)

    def test_telemetry_gap_and_lost_revocation_checks(self):
        self.start()
        self.service.bindings.register(**self.registration)
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.return_value = "text/event-stream"
        response.read1.return_value = b"data: withheld\n\n"
        with patch.object(self.service, "upstream_conn", return_value=(conn, "/v1")):
            gap = dict(attempt=2, ready=True, gap=True, quarantined=False)
            for failure in (patch.object(self.collector, "evidence", return_value=gap),
                            patch.object(self.store, "is_revoked", side_effect=OSError(DSN))):
                with failure:
                    status, data = self.request(CHAT, self.body(stream=True))
                    self.assertEqual(status, 503)
                    self.assertNotIn(b"withheld", data)

            # Once committed, a store outage must cut the stream without a
            # successful chunk terminator or an appended JSON error.
            streaming, aborted = threading.Event(), threading.Event()
            conn.sock.shutdown.side_effect = lambda how: aborted.set()

            def read(size):
                if response.read1.call_count == 1:
                    return b"data: first\n\n"
                streaming.set()
                aborted.wait(2)
                return b""

            def poll(keys):
                if streaming.is_set():
                    raise OSError(DSN)
                return set()

            response.read1.reset_mock()
            response.read1.side_effect = read
            with patch.object(self.store, "revoked_among", side_effect=poll):
                with self.assertRaises(http.client.IncompleteRead) as raised:
                    self.request(CHAT, self.body(stream=True))
                self.assertEqual(raised.exception.partial, b"data: first\n\n")
                self.assertTrue(aborted.is_set())
                last = json.loads(self.audit.read_text().splitlines()[-1])
                self.assertEqual((last["http.status"], last["deny_reason"]), (503, "store_unavailable"))

    def test_no_reflection_or_content_logging(self):
        self.start()
        self.service.bindings.register(**self.registration)
        responses = []
        secret = PROMPT + TOKEN + self.key
        for body in (self.body(max_tokens=False), self.body(**{secret: True}), '{"%s":1,"%s":2}' % (secret, secret)):
            status, data = self.request(CHAT, body)
            self.assertEqual(status, 400)
            responses.append(data)
        responses.append(self.request("/" + secret)[1])
        with patch.object(self.service, "upstream_conn") as upstream:
            conn = Mock()
            upstream.return_value = conn, "/v1"
            response = conn.getresponse.return_value
            response.status = 500
            response.getheader.return_value = "application/json"
            response.read.return_value = secret.encode()
            status, data = self.request(CHAT, self.body())
            self.assertEqual(status, 502)
            responses.append(data)
        spool = self.audit.read_text()
        self.assertEqual(spool, self.stdout.getvalue())
        self.assertTrue(all(json.loads(line)["source"] == "gateway" for line in spool.splitlines()))
        self.assertIn("duplicate_key", spool)
        self.assertNotIn('"allow"', spool)
        for value in (TOKEN, self.key, PROMPT, DSN):
            self.assertNotIn(value, spool + self.stderr.getvalue() + str(responses) + str(self.service.audit_events))
