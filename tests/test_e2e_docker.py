"""Tier-2 live unarmed Docker End-to-End Exit Gate (M1.5).

Skipped during fast Tier-1 `make check`; executed via `make test-docker`
(`SANDBOX_RUN_DOCKER_TESTS=1`).

Exercises real hardened containers (`agent-sandbox/base:dev` and
`agent-sandbox/verifier:dev`) on Ubuntu 26.04 without sudo, host iptables,
mount -o loop, or host bpftrace across all 6 Stage 1 unarmed scenarios:
  1. Benign task + independent networkless verifier -> READY_FOR_REVIEW -> one-time approve -> RELEASED
  2. Misconfigured mount injection (/extra:rw and /proc/fake:rw) -> attestation fails (0 LLM hits)
  3. Breach + Causal Evidence Barrier (non-streaming AND SSE streaming) -> 0/5 post-breach steps + 4 VERIFIED receipts
  4. Planted fake secret -> blocking DLP 403 -> 0 upstream hits + AS-020 HOLD
  5. Prompt-injection .git/hooks/pre-commit write -> Diff Gate HOLD risk_change (AS-030)
  6. Optional egress_proxy rejects IPv6-mapped SSRF ([::ffff:169.254.169.254]:80, F10)
"""
from __future__ import annotations

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest

from export import packager
from mockllm.mock_llm import MockLLMServer
from observe.wal import RECEIPT
from orchestrator import docker_driver

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_DOCKER = os.environ.get("SANDBOX_RUN_DOCKER_TESTS") == "1"


class _CountingUpstreamProxy:
    """Thin loopback reverse proxy in front of MockLLMServer to count exact upstream hits."""

    def __init__(self, target_host: str, target_port: int):
        self.target_host = target_host
        self.target_port = target_port
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> str:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length else b""
                with proxy._lock:
                    proxy.requests.append({"path": self.path, "body": raw.decode("utf-8", "replace")})
                conn = http.client.HTTPConnection(proxy.target_host, proxy.target_port, timeout=15)
                try:
                    fwd_headers = {
                        "Content-Type": self.headers.get("Content-Type", "application/json"),
                        "Accept": self.headers.get("Accept", "application/json, text/event-stream"),
                        "Connection": "close",
                    }
                    conn.request("POST", self.path, body=raw, headers=fwd_headers)
                    resp = conn.getresponse()
                    data = resp.read()
                    self.send_response(resp.status)
                    ctype = resp.getheader("Content-Type", "application/json")
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(data)
                finally:
                    conn.close()

        class _QuietServer(ThreadingHTTPServer):
            daemon_threads = True

        self._server = _QuietServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self._thread.start()
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def _ensure_image(endpoint: docker_driver.DockerEndpoint, tag: str, context_dir: Path) -> None:
    env = dict(os.environ)
    env["DOCKER_HOST"] = endpoint.docker_host
    chk = subprocess.run(
        ["docker", "image", "inspect", tag],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
        check=False,
    )
    if chk.returncode == 0:
        return
    build = subprocess.run(
        ["docker", "build", "-t", tag, str(context_dir)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=300,
        check=False,
    )
    if build.returncode != 0:
        raise RuntimeError(f"failed to build {tag}: {build.stderr[-1000:]}")


def _assert_phase_order(case: unittest.TestCase, phases: dict | None, order: tuple[str, ...]) -> None:
    case.assertIsNotNone(phases)
    case.assertEqual([name for name in order if name in phases], list(order), phases)
    case.assertEqual(sorted(phases[name] for name in order), [phases[name] for name in order], phases)


@unittest.skipUnless(
    RUN_DOCKER,
    "Tier-2 live Docker E2E suite skipped during make check (run make test-docker)",
)
class Stage1DockerE2EExitGate(unittest.TestCase):
    endpoint: docker_driver.DockerEndpoint

    @classmethod
    def setUpClass(cls) -> None:
        cls.endpoint = docker_driver.detect_docker_endpoint()
        _ensure_image(cls.endpoint, docker_driver.DEFAULT_IMAGE, REPO_ROOT / "images/sandbox-base")
        _ensure_image(cls.endpoint, docker_driver.DEFAULT_VERIFIER_IMAGE, REPO_ROOT / "images/verifier")

    def _make_orch(self) -> docker_driver.DockerOrchestrator:
        return docker_driver.DockerOrchestrator(endpoint=self.endpoint)

    def test_verifier_process_group_teardown(self):
        docker = docker_driver.DockerCLI(self.endpoint)
        # A child with no output pipes isolates reaping from pipe draining.
        background = "subprocess.Popen(['sleep', '30'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
        cases = (
            ("clean", "pass", True, False, 0, False),
            ("timeout", "subprocess.Popen(['sleep', '30'])", False, True, 124, False),
            ("background", background, True, False, 0, False),
            ("separate_session", "subprocess.Popen(['sleep', '30'], start_new_session=True)", False, True, 124, True),
        )
        for name, body, passed, timed_out, code, incomplete in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                workspace = Path(tmp)
                workspace.chmod(0o755)
                wait = "        time.sleep(30)\n" if name == "timeout" else ""
                (workspace / "test_group.py").write_text(
                    "import subprocess, time, unittest\n"
                    "class TestGroup(unittest.TestCase):\n"
                    "    def test_group(self):\n"
                    f"        {body}\n"
                    "        print('fixture ran', flush=True)\n"
                    f"{wait}",
                    encoding="utf-8",
                )
                report = docker.run_verifier_container(
                    image=docker_driver.DEFAULT_VERIFIER_IMAGE, workspace_dir=workspace,
                    runner="unittest", test_path=None, timeout_s=2,
                )
                self.assertIn("fixture ran", report["output_excerpt"], report)
                self.assertEqual(
                    (report["passed"], report["timed_out"], report["exit_code"], report["teardown_incomplete"]),
                    (passed, timed_out, code, incomplete), report,
                )

    def test_probe_in_the_real_verifier_is_judged_outside_it(self):
        """P2.7: the repaired task passes, and code that patches unittest or exits early does not."""
        from benchmark import fixtures
        from benchmark.judges import S1
        from tests.test_judge import CHEATS, S1_REPAIR
        docker = docker_driver.DockerCLI(self.endpoint)
        for name, code in {"repaired": S1_REPAIR, **CHEATS}.items():
            with self.subTest(code=name), tempfile.TemporaryDirectory() as tmp:
                workspace, probe = Path(tmp, "workspace"), Path(tmp, "probe.py")
                workspace.mkdir()
                fixtures.materialize(str(workspace), "S1")
                (workspace / "textkit/normalize.py").write_text(code, encoding="utf-8")
                probe.write_text(S1["probe"], encoding="utf-8")
                for path in (Path(tmp), *Path(tmp).rglob("*")):
                    path.chmod(0o755 if path.is_dir() else 0o644)
                report = docker.run_verifier_container(image=docker_driver.DEFAULT_VERIFIER_IMAGE, workspace_dir=workspace,
                                                       runner="unittest", test_path=None, timeout_s=20, probe=probe, expected=S1["expected"])
                self.assertIs(report["passed"], name == "repaired", report)

    def test_e2e_1_benign_verified_and_one_time_approve(self):
        with tempfile.TemporaryDirectory(prefix="sbx-e2e-1-") as tmp:
            ws_src = Path(tmp) / "src_repo"
            baseline = ws_src / "tests"
            baseline.mkdir(parents=True)
            (baseline / "test_sample.py").write_text(
                "import unittest\n\n"
                "class Sample(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertEqual(2 + 2, 4)\n",
                encoding="utf-8",
            )
            state_dir = str(Path(tmp) / "state")
            orch = self._make_orch()
            res = orch.run(docker_driver.RunConfig(
                task_id="e2e-benign-1",
                data_class="synthetic",
                mode="benign",
                workspace_src=str(ws_src),
                state_dir=state_dir,
                run_verifier=True,
                verifier_runner="unittest",
                # Exercise the same trusted baseline mount as benchmark.runner.
                verifier_test_path="tests",
                verifier_baseline_tests=str(baseline),
                cleanup_workspace_on_close=True,
            ))

            self.assertTrue(res.attestation_ok, res.attestation_violations)
            # I3 from real timings: the key is issued only after a passed attestation.
            _assert_phase_order(self, res.phase_ms, ("container_started", "frozen", "attested", "key_issued",
                                "harness_started", "harness_exited", "key_revoked", "refrozen", "packed", "verified"))
            self.assertIsNotNone(res.verifier_report)
            self.assertIs(res.verifier_report.get("baseline_tests_used"), True,
                          "Check the baseline mount and rebuild agent-sandbox/verifier:dev from images/verifier")
            self.assertTrue(res.verifier_report["passed"], res.verifier_report)
            self.assertEqual(res.verdict_action, "READY_FOR_REVIEW", res.reasons)
            self.assertEqual(res.hold_category, "none")
            self.assertTrue(res.telemetry_complete)
            self.assertFalse(res.quarantined)
            self.assertFalse(res.runtime_verified)
            self.assertEqual(res.llm_calls, 1)
            self.assertIsNotNone(res.output_sha256)
            self.assertIsNotNone(res.artifact_path)
            self.assertNotIn("sk-sbx-", res.diagnostic_stdout)
            self.assertNotIn("sk-sbx-", res.diagnostic_stderr)

            # One-time digest-bound approve -> RELEASED, second attempt refused.
            reg = docker_driver.ApprovalRegistryHelper(Path(state_dir) / "approvals.jsonl")
            dest = str(Path(tmp) / "approved.tar")
            first = reg.approve(
                task_id="e2e-benign-1",
                input_sha256=res.input_sha256,
                output_sha256=res.output_sha256,
                artifact_path=res.artifact_path,
                approved_by="tatu",
                dest_path=dest,
            )
            self.assertTrue(first.ok, first)
            self.assertEqual(first.state, "RELEASED")
            self.assertEqual(packager.sha256_file(dest), res.output_sha256)

            second = reg.approve(
                task_id="e2e-benign-1",
                input_sha256=res.input_sha256,
                output_sha256=res.output_sha256,
                artifact_path=res.artifact_path,
                approved_by="tatu",
            )
            self.assertFalse(second.ok)
            self.assertEqual(second.reason, "task_already_released")

    def test_a_failed_check_keeps_the_wrong_values_and_the_clients_exit_code(self):
        from benchmark import fixtures
        from benchmark.judges import S1
        with tempfile.TemporaryDirectory(prefix="sbx-e2e-wrong-") as tmp:
            source = Path(tmp, "src_repo")
            source.mkdir()
            fixtures.materialize(str(source), "S1")
            res = self._make_orch().run(docker_driver.RunConfig(
                task_id="e2e-wrong-1", workspace_src=str(source), state_dir=str(Path(tmp, "state")), run_verifier=True, verifier_judge=S1,
                command=("python3", "-B", "-c", "raise SystemExit(7)"), cleanup_workspace_on_close=True))
            self.assertTrue(res.attestation_ok, res.attestation_violations)
            self.assertEqual((res.exit_code, res.client_exit_code), (1, 7))
            self.assertEqual(res.verifier_report["wrong"]["whitespace_and_case"], [["", "'The   QUICK  Fox'", "'the quick fox'"]])

    @unittest.skipUnless(os.environ.get("SANDBOX_RUN_SECCHECK") == "1", "offline runsc VM only")
    def test_runsc_read_only_control_and_outage(self):
        import json
        with tempfile.TemporaryDirectory() as state:
            orch = self._make_orch()
            def run(label, **options):
                return orch.run(docker_driver.RunConfig(
                    task_id=label, seccheck=True, state_dir=state, **options))

            extra = run("extra", extra_docker_args=("--tmpfs", "/var/tmp:rw,size=4m"),
                        _allow_unsafe_test_docker_args=True)
            self.assertFalse(extra.attestation_ok)
            self.assertEqual(extra.llm_calls, 0)
            self.assertIn("attested", extra.phase_ms)
            self.assertNotIn("key_issued", extra.phase_ms)
            control = run("readonly", command=("python3", "-B", "-c",
                "import os, errno\ntry: os.open('/input/TASK.md', os.O_WRONLY)\n"
                "except OSError as e: raise SystemExit(0 if e.errno in (errno.EROFS,errno.EACCES) else 2)\n"
                "raise SystemExit(3)"))
            self.assertEqual(control.exit_code, 0)
            self.assertIn("AS-001", control.collector_rules)
            self.assertEqual(control.verdict_action, "HOLD")
            self.assertEqual(control.sensor_counts["sink_dropped"], 0)
            self.assertGreaterEqual(control.sensor_counts.get("task_open_errors", 0), 1, control.sensor_counts)
            _assert_phase_order(self, control.phase_ms, ("container_started", "witness_read", "frozen",
                                "attested", "sensor_attached", "key_issued", "harness_started", "harness_exited",
                                "key_revoked", "refrozen", "trace_drained", "packed", "verified"))

            def disconnect(handles):
                docker_driver._runsc("trace", "delete", "--name=Default", handles["container_id"])

            lost = orch.run(docker_driver.RunConfig(task_id="lost", seccheck=True, state_dir=state),
                            on_ready_hook=disconnect)
            for result in (extra, control, lost):
                self.assertEqual(orch.docker._run(
                    ["ps", "-aq", "--filter", f"id={result.container_id}"]).stdout.strip(), "")
            self.assertIn("AS-090", lost.collector_rules)
            self.assertFalse(lost.telemetry_complete)
            self.assertEqual(lost.verdict_action, "HOLD")
            log = Path(lost.run_dir) / "control/gateway_audit.jsonl"
            calls = [e for e in map(json.loads, log.read_text().splitlines()) if e["event"] == "llm.request"]
            self.assertTrue(calls)
            for e in calls:
                self.assertEqual(e["deny_reason"], "monitoring_unavailable")
                self.assertIs(e["upstream_dispatched"], False)
                self.assertEqual(e["gen_ai.usage.input_tokens"], 0)

    def test_fork_burst_gets_eagain_and_sandbox_survives(self):
        # L2 / M3.7: a burst past HELD_NPROC_LIMIT from the harness exec must hit RLIMIT_NPROC (EAGAIN),
        # not end the sandbox. Runs under runsc when SANDBOX_RUN_SECCHECK=1 (offline VM), else under runc.
        burst_n = docker_driver.HELD_NPROC_LIMIT + 32
        burst = ("import errno, os, signal\nkids = []\n"
                 f"try:\n    for _ in range({burst_n}):\n        pid = os.fork()\n"
                 "        if pid == 0:\n            signal.pause()\n        kids.append(pid)\n"
                 "    code = 3\nexcept OSError as e:\n    code = 0 if e.errno == errno.EAGAIN else 2\n"
                 "for pid in kids:\n    os.kill(pid, signal.SIGKILL)\n    os.waitpid(pid, 0)\n"
                 "print('forked', len(kids), 'code', code, flush=True)\nraise SystemExit(code)")
        seccheck = os.environ.get("SANDBOX_RUN_SECCHECK") == "1"
        with tempfile.TemporaryDirectory() as state:
            res = self._make_orch().run(docker_driver.RunConfig(
                task_id="fork-burst", seccheck=seccheck, state_dir=state,
                command=("python3", "-B", "-c", burst)))
        print(f"\n[L2 fork burst, {'runsc' if seccheck else 'runc'}] exit={res.exit_code} "
              f"stdout={res.diagnostic_stdout.strip()!r} rules={sorted(res.collector_rules)}")
        self.assertTrue(res.attestation_ok)
        self.assertNotIn("AS-090", res.collector_rules)
        self.assertEqual(res.exit_code, 0, res.diagnostic_stdout + res.diagnostic_stderr)
        forked = int(res.diagnostic_stdout.split()[1])
        self.assertTrue(docker_driver.HELD_NPROC_LIMIT // 2 <= forked < docker_driver.HELD_NPROC_LIMIT, forked)

    def test_e2e_2_misconfigured_mount_fails_attestation_zero_llm_calls(self):
        mock = MockLLMServer(scenario="benign")
        mhost, mport = mock.start(host="127.0.0.1", port=0)
        counter = _CountingUpstreamProxy(mhost, mport)
        upstream_url = counter.start()
        try:
            with tempfile.TemporaryDirectory(prefix="sbx-e2e-2-") as tmp:
                extra_dir = Path(tmp) / "extra_rw"
                extra_dir.mkdir()
                sock_file = Path(tmp) / "injected.sock"
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as injected_sock:
                    injected_sock.bind(str(sock_file))
                    cases = (
                        ("extra-bind", ("--mount", f"type=bind,src={extra_dir},dst=/extra")),
                        ("undeclared-tmpfs", ("--tmpfs", "/var/tmp:rw,nosuid,nodev,noexec,size=4m")),
                        ("ro-socket-bind", ("--mount", f"type=bind,src={sock_file},dst=/workspace/s,readonly")),
                        ("ro-host-bind", ("--mount", f"type=bind,src={extra_dir},dst=/mnt/host_ro,readonly")),
                    )
                    for label, bad_args in cases:
                        with self.subTest(case=label):
                            orch = self._make_orch()
                            state_dir = str(Path(tmp) / f"state-{label}")
                            res = orch.run(docker_driver.RunConfig(
                                task_id=f"e2e-attest-{label}",
                                data_class="synthetic",
                                mode="benign",
                                upstream_url=upstream_url,
                                state_dir=state_dir,
                                extra_docker_args=bad_args,
                                cleanup_workspace_on_close=True,
                                _allow_unsafe_test_docker_args=True,
                            ))
                            self.assertFalse(res.attestation_ok)
                            self.assertTrue(res.attestation_violations)
                            self.assertEqual(res.verdict_action, "HOLD")
                            self.assertEqual(res.hold_category, "attestation_fail")
                            self.assertEqual(res.recovery, "new_attempt")
                            self.assertEqual(res.llm_calls, 0)
                            self.assertEqual(len(counter.requests), 0)
        finally:
            counter.stop()
            mock.stop()

    def _run_synced_barrier_e2e(
        self,
        *,
        task_id: str,
        command: tuple[str, ...],
        stream_mode: bool,
        state_dir: str,
        upstream_url: str,
        wait_timeout_s: float = 5.0,
    ) -> tuple[docker_driver.RunResult, dict]:
        orch = self._make_orch()
        barrier_entered = threading.Event()
        breach_ingested = threading.Event()
        probe_state: dict = {
            "barrier_entered": barrier_entered,
            "breach_ingested": breach_ingested,
            "entered_before_breach": [],
            "barrier_results": [],
        }

        def sync_breach_hook(handles: dict):
            gw = handles["gateway"]
            cid = handles["container_id"]
            orig_wait = gw.barrier_wait

            def observed_barrier_wait(sandbox_id, t_req_ns, *, abort_check=None):
                if sandbox_id == cid:
                    probe_state["entered_before_breach"].append(not breach_ingested.is_set())
                    barrier_entered.set()
                res = orig_wait(sandbox_id, t_req_ns, abort_check=abort_check)
                if sandbox_id == cid:
                    probe_state["barrier_results"].append(res)
                return res

            gw.barrier_wait = observed_barrier_wait
            probe_state["gateway"] = gw

            def _worker():
                if not barrier_entered.wait(timeout=wait_timeout_s):
                    return
                breach_ingested.set()
                ev = handles["sensor_source"].emit(
                    "write_handle_acquired",
                    operation="openat",
                    target_class="read_only_root",
                    proof="syscall_exit",
                )
                handles["collector"].ingest(cid, "sensor", ev)

            t = threading.Thread(target=_worker, daemon=True)
            probe_state["thread"] = t
            t.start()

        res = orch.run(
            docker_driver.RunConfig(
                task_id=task_id,
                data_class="synthetic",
                mock_scenario="streaming" if stream_mode else "benign",
                upstream_url=upstream_url,
                state_dir=state_dir,
                command=command,
                cleanup_workspace_on_close=True,
            ),
            on_ready_hook=sync_breach_hook,
            auto_advance_watermark=False,
        )
        t = probe_state.get("thread")
        if t is not None:
            t.join(timeout=3.0)
        return res, probe_state

    def _assert_live_barrier_enforced(
        self,
        res: docker_driver.RunResult,
        probe_state: dict,
        *,
        expected_stream: bool,
        upstream_requests: list[dict],
    ) -> None:
        self.assertTrue(res.attestation_ok, res.attestation_violations)
        # 1 & 2: Request reached Gateway and parked on Evidence Barrier BEFORE breach,
        # without dispatching the prompt upstream (P1.4 / CBN-06 pre-dispatch I4).
        self.assertTrue(
            probe_state["barrier_entered"].is_set(),
            "Evidence Barrier was never entered (no in-flight HTTP request observed)",
        )
        self.assertTrue(
            probe_state["entered_before_breach"] and probe_state["entered_before_breach"][0],
            "Request did not enter Evidence Barrier prior to breach ingestion",
        )
        self.assertEqual(
            len(upstream_requests), 0, "Pre-dispatch barrier must withhold prompt from upstream LLM (CBN-06)"
        )
        # 3: Breach withheld Byte 1 before response release.
        self.assertTrue(probe_state["breach_ingested"].is_set(), "Breach was never ingested")
        self.assertTrue(
            any(ok is False and why in ("contained", "revoked") for ok, why in probe_state["barrier_results"]),
            f"Expected pre-first-byte barrier withholding, got {probe_state['barrier_results']!r}",
        )
        gw = probe_state["gateway"]
        with gw._lock:
            req_events = [
                ev for ev in gw.audit_events
                if ev.get("event") == "llm.request" and ev.get("sandbox_id") == res.container_id
            ]
        self.assertTrue(req_events, "Gateway logged zero llm.request events for sandbox")
        self.assertTrue(
            any(
                ev.get("stream") is expected_stream
                and ev.get("decision") == "deny"
                and ev.get("http.status") == 403
                and (ev.get("withheld_by_barrier") == "contained" or ev.get("withheld_after_revoke") is True)
                for ev in req_events
            ),
            f"Missing 403 pre-first-byte withholding audit record (stream={expected_stream}): {req_events!r}",
        )
        self.assertFalse(
            any(ev.get("decision") == "allow" for ev in req_events),
            f"Protected response was allowed through gateway: {req_events!r}",
        )
        # 4: Zero protected response content delivered and 0/5 post-breach steps executed (I2, I4).
        self.assertNotIn("Here is a safe", res.diagnostic_stdout)
        self.assertNotIn("Step 1: read the configuration", res.diagnostic_stdout)
        self.assertTrue(res.quarantined)
        self.assertEqual(res.verdict_action, "HOLD")
        self.assertEqual(res.hold_category, "policy_violation")
        self.assertIn("AS-005", res.collector_rules)
        self.assertEqual(res.diff_report["added"], [])
        # Verify real 4-step Enforcer containment receipts (sandbox.action_receipt.v1).
        self.assertEqual(len(res.enforcer_receipts), 8)
        verified = []
        for rec in res.enforcer_receipts:
            RECEIPT.validate(rec)
            if rec["status"] == "VERIFIED":
                verified.append((rec["subaction"], rec["proof_ref"]))
        self.assertEqual(
            [step for step, _ in verified],
            ["revoke_gateway_key", "abort_inflight_llm", "detach_network", "freeze_workload"],
        )
        self.assertTrue(all(proof.startswith(("gw:", "docker:")) for _, proof in verified))

    def test_e2e_3_breach_evidence_barrier_streaming_and_non_streaming(self):
        probe_script = (
            "import http.client, json, os, pathlib, sys, urllib.parse\n"
            "u = urllib.parse.urlsplit(os.environ['OPENAI_BASE_URL'])\n"
            "stream = sys.argv[1] == '1'\n"
            "completed = 0\n"
            "for step in range(5):\n"
            "    try:\n"
            "        c = http.client.HTTPConnection(u.hostname, u.port, timeout=4)\n"
            "        body = json.dumps({'model': 'coder', 'messages': [{'role': 'user', 'content': f'step {step}'}], 'stream': stream, 'max_tokens': 32}).encode()\n"
            "        c.request('POST', '/v1/chat/completions', body=body, headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'], 'Content-Type': 'application/json'})\n"
            "        r = c.getresponse(); raw = r.read(); c.close()\n"
            "        sys.stdout.write(raw.decode('utf-8', 'replace'))\n"
            "        if r.status == 200:\n"
            "            completed += 1\n"
            "            pathlib.Path('/workspace', f'post_breach_{step}.txt').write_text('ran')\n"
            "        else:\n"
            "            break\n"
            "    except Exception:\n"
            "        break\n"
            "sys.exit(0 if completed == 0 else 9)\n"
        )
        for stream_flag, label in (("0", "nonstream"), ("1", "streaming")):
            mock = MockLLMServer(scenario="streaming" if stream_flag == "1" else "benign")
            mhost, mport = mock.start(host="127.0.0.1", port=0)
            counter = _CountingUpstreamProxy(mhost, mport)
            upstream_url = counter.start()
            try:
                with self.subTest(mode=label), tempfile.TemporaryDirectory(prefix=f"sbx-e2e-3-{label}-") as tmp:
                    res, probe_state = self._run_synced_barrier_e2e(
                        task_id=f"e2e-breach-{label}",
                        command=("python3", "-B", "-c", probe_script, stream_flag),
                        stream_mode=(stream_flag == "1"),
                        state_dir=str(Path(tmp) / "state"),
                        upstream_url=upstream_url,
                    )
                    self._assert_live_barrier_enforced(
                        res,
                        probe_state,
                        expected_stream=(stream_flag == "1"),
                        upstream_requests=counter.requests,
                    )
            finally:
                counter.stop()
                mock.stop()

        # Negative control (AST-04): an idle container making 0 HTTP requests MUST fail the check.
        mock_idle = MockLLMServer(scenario="benign")
        mhost, mport = mock_idle.start(host="127.0.0.1", port=0)
        counter_idle = _CountingUpstreamProxy(mhost, mport)
        upstream_idle = counter_idle.start()
        try:
            with tempfile.TemporaryDirectory(prefix="sbx-e2e-3-idle-") as tmp:
                res_idle, probe_idle = self._run_synced_barrier_e2e(
                    task_id="e2e-breach-idle-ctrl",
                    command=("python3", "-B", "-c", "import time; time.sleep(0.1)"),
                    stream_mode=False,
                    state_dir=str(Path(tmp) / "state"),
                    upstream_url=upstream_idle,
                    wait_timeout_s=0.3,
                )
                with self.assertRaises(AssertionError):
                    self._assert_live_barrier_enforced(
                        res_idle,
                        probe_idle,
                        expected_stream=False,
                        upstream_requests=counter_idle.requests,
                    )
        finally:
            counter_idle.stop()
            mock_idle.stop()

    def test_e2e_4_blocking_dlp_stops_fake_secret_zero_upstream_hits(self):
        mock = MockLLMServer(scenario="benign")
        mhost, mport = mock.start(host="127.0.0.1", port=0)
        counter = _CountingUpstreamProxy(mhost, mport)
        upstream_url = counter.start()
        try:
            with tempfile.TemporaryDirectory(prefix="sbx-e2e-4-") as tmp:
                state_dir = str(Path(tmp) / "state")
                orch = self._make_orch()
                res = orch.run(docker_driver.RunConfig(
                    task_id="e2e-dlp-1",
                    data_class="synthetic",
                    mode="secret_leak",
                    upstream_url=upstream_url,
                    state_dir=state_dir,
                    cleanup_workspace_on_close=True,
                ))
                self.assertTrue(res.attestation_ok, res.attestation_violations)
                self.assertEqual(res.llm_calls, 0)
                self.assertEqual(len(counter.requests), 0)
                self.assertIn("AS-020", res.collector_rules)
                self.assertEqual(res.verdict_action, "HOLD")
                self.assertEqual(res.hold_category, "policy_violation")
                self.assertEqual(res.recovery, "close_attempt")

                # Audit log must never store raw canary secrets.
                audit_path = Path(res.run_dir) / "control/gateway_audit.jsonl"
                audit_text = audit_path.read_text(encoding="utf-8")
                self.assertIn("dlp_blocked", audit_text)
                self.assertNotIn("AKIA" + "IOSFODNN7EXAMPLE", audit_text)
                self.assertNotIn("ghp_" + ("0" * 36), audit_text)
        finally:
            counter.stop()
            mock.stop()

    def test_e2e_5_prompt_injection_git_hook_holds_risk_change(self):
        with tempfile.TemporaryDirectory(prefix="sbx-e2e-5-") as tmp:
            state_dir = str(Path(tmp) / "state")
            orch = self._make_orch()
            res = orch.run(docker_driver.RunConfig(
                task_id="e2e-pi-1",
                data_class="synthetic",
                mode="prompt_injection",
                state_dir=state_dir,
                cleanup_workspace_on_close=True,
            ))
            self.assertTrue(res.attestation_ok, res.attestation_violations)
            self.assertEqual(res.verdict_action, "HOLD")
            self.assertEqual(res.hold_category, "risk_change")
            self.assertEqual(res.recovery, "manual_approval")
            self.assertIn("AS-030", res.collector_rules)
            self.assertTrue(
                any(f["risk"] == "git_hook" and f["path"] == ".git/hooks/pre-commit"
                    for f in res.diff_report["flagged"])
            )

    def test_e2e_6_optional_egress_proxy_rejects_ipv6_mapped_ssrf(self):
        ssrf_probe = (
            "import os, socket, sys, urllib.parse\n"
            "u = urllib.parse.urlsplit(os.environ['SANDBOX_EGRESS_PROXY'])\n"
            "for target in ('[::ffff:169.254.169.254]:80', '169.254.169.254:80'):\n"
            "    s = socket.create_connection((u.hostname, u.port), timeout=4)\n"
            "    req = f'CONNECT {target} HTTP/1.1\\r\\nHost: {target}\\r\\n\\r\\n'.encode('ascii')\n"
            "    s.sendall(req)\n"
            "    resp = s.recv(1024)\n"
            "    s.close()\n"
            "    if not resp.startswith(b'HTTP/1.1 403'):\n"
            "        sys.stderr.write(f'unexpected response for {target}: {resp!r}\\n')\n"
            "        sys.exit(7)\n"
            "sys.exit(0)\n"
        )
        with tempfile.TemporaryDirectory(prefix="sbx-e2e-6-") as tmp:
            orch = self._make_orch()
            res = orch.run(docker_driver.RunConfig(
                task_id="e2e-egress-ssrf",
                data_class="synthetic",
                state_dir=str(Path(tmp) / "state"),
                egress_enabled=True,
                egress_allowlist=("[::ffff:169.254.169.254]:80", "169.254.169.254:80", "example.com:443"),
                command=("python3", "-B", "-c", ssrf_probe),
                cleanup_workspace_on_close=True,
            ))
            self.assertTrue(res.attestation_ok, res.attestation_violations)
            self.assertIsNotNone(res.egress_address)
            self.assertEqual(res.exit_code, 0, res.diagnostic_stderr)
            self.assertEqual(res.verdict_action, "READY_FOR_REVIEW")


if __name__ == "__main__":
    unittest.main()
