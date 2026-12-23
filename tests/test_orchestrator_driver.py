"""Tier-1 unit & in-process integration tests for orchestrator/docker_driver.py and cli.py.

Runs without Docker in <2 s inside `make check`, wiring real GatewayService,
MockLLMServer, Collector, Enforcer, diff_gate, packager, ApprovalRegistry,
EgressProxy, and images/sandbox-base/reference_harness.py via a fake DockerCLI.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from egress.egress_proxy import EgressConfigError
from export import packager
from images.harnesses import registry
from observe.wal import RECEIPT
from orchestrator import attest, cli, docker_driver

REPO_ROOT = Path(__file__).resolve().parents[1]
HARNESS_SCRIPT = str(REPO_ROOT / "images/sandbox-base/reference_harness.py")


class FakeDockerCLI:
    """In-process DockerCLI stand-in executing harness subprocesses against loopback."""

    def __init__(self, *, mode: str = "rootful_unarmed"):
        self.endpoint = docker_driver.DockerEndpoint(
            docker_host="unix:///tmp/fake-docker.sock",
            mode=mode,
            socket_path="/tmp/fake-docker.sock",
            boundary_note="fake Tier-1 test backend",
        )
        self.containers: dict[str, dict] = {}
        self.networks: set[str] = set()
        self.exec_argvs: list[list[str]] = []
        self.unpaused: list[str] = []

    def list_network_subnets(self) -> set[int]:
        return set()

    def create_internal_network(self, name: str, subnet: str, gateway: str, run_id: str) -> None:
        self.networks.add(name)

    def remove_network(self, name: str) -> None:
        self.networks.discard(name)

    def run_held_container(
        self,
        *,
        name: str,
        image: str,
        network: str,
        spec: attest.AttestationSpec,
        input_dir: Path,
        workspace_dir: Path,
        run_id: str,
        task_id: str,
        memory_mib: int,
        nproc_limit: int,
        extra_args: tuple[str, ...] = (),
        timeout_s: float = 90.0,
    ) -> str:
        cid = (run_id * 2)[:64]
        self.containers[cid] = {
            "Id": cid,
            "Image": "sha256:" + ("a" * 64),
            "State": {"Pid": os.getpid(), "Paused": False, "Running": True},
            "NetworkSettings": {"Networks": {network: {"IPAddress": "127.0.0.1"}}},
            "HostConfig": {"ReadonlyRootfs": True, "Privileged": False, "IpcMode": "none"},
            "Mounts": [
                {"Type": "bind", "Source": str(input_dir), "Destination": "/input", "RW": False},
                {"Type": "bind", "Source": str(workspace_dir), "Destination": "/workspace", "RW": True},
            ],
            "HostnamePath": f"/var/lib/docker/containers/{cid}/hostname",
            "HostsPath": f"/var/lib/docker/containers/{cid}/hosts",
            "ResolvConfPath": f"/var/lib/docker/containers/{cid}/resolv.conf",
            "_input_dir": str(input_dir),
            "_workspace_dir": str(workspace_dir),
            "_extra_args": extra_args,
        }
        return cid

    def inspect_container(self, cid: str) -> dict:
        return self.containers[cid]

    def pause_container(self, cid: str) -> None:
        if cid in self.containers:
            self.containers[cid]["State"]["Paused"] = True

    def unpause_container(self, cid: str) -> None:
        self.containers[cid]["State"]["Paused"] = False
        self.unpaused.append(cid)

    def disconnect_network(self, network: str, cid: str) -> None:
        if cid in self.containers:
            self.containers[cid]["NetworkSettings"]["Networks"].pop(network, None)

    def remove_container(self, cid: str) -> None:
        if cid in self.containers:
            self.containers[cid]["State"]["Running"] = False
            self.containers.pop(cid, None)

    def start_exec(
        self,
        *,
        cid: str,
        uid_gid: str,
        env_vars: dict[str, str],
        command: list[str],
    ) -> subprocess.Popen:
        c = self.containers[cid]
        # Mirror real DockerCLI argv shape (`-e KEY` only, never secret value in argv).
        recorded_argv = ["docker", "exec", "-u", uid_gid, "-w", "/workspace"]
        for k in sorted(env_vars):
            recorded_argv.extend(["-e", k])
        recorded_argv.append(cid)
        recorded_argv.extend(command)
        self.exec_argvs.append(recorded_argv)

        mapped = list(command)
        if len(mapped) >= 3 and mapped[2] == "/opt/sandbox/reference_harness.py":
            mapped = [
                sys.executable, "-B", HARNESS_SCRIPT,
                *mapped[3:],
                "--workspace", c["_workspace_dir"],
                "--input-dir", c["_input_dir"],
            ]
        elif mapped and mapped[0] == "python3":
            mapped[0] = sys.executable

        env = dict(os.environ)
        env.update(env_vars)
        env["SANDBOX_WORKSPACE"] = c["_workspace_dir"]
        env["SANDBOX_INPUT_DIR"] = c["_input_dir"]
        return subprocess.Popen(
            mapped,
            cwd=c["_workspace_dir"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def purge_workspace_as_uid(self, image: str, workspace_dir: Path, uid_gid: str = "10001:10001") -> None:
        pass


class _LoopbackOrchestrator(docker_driver.DockerOrchestrator):
    """Subclass that puts the run's network on loopback for Tier-1 tests."""

    def _create_network(self, name: str, run_id: str) -> str:
        self.docker.create_internal_network(name, "10.89.99.0/24", "127.0.0.1", run_id)
        return "127.0.0.1"


def _pass_attest(_pid: int, _spec: attest.AttestationSpec, *, mode_resolver=None) -> attest.AttestationResult:
    return attest.AttestationResult(True, (), "b" * 64)


def _fail_attest(_pid: int, _spec: attest.AttestationSpec, *, mode_resolver=None) -> attest.AttestationResult:
    return attest.AttestationResult(False, ("unexpected writable mount",), "c" * 64)


def _run_cli(argv: list[str], *, orchestrator_factory=None) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    kwargs = {}
    if orchestrator_factory is not None:
        kwargs["orchestrator_factory"] = orchestrator_factory
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        rc = cli.main(argv, **kwargs)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _make_synced_barrier_hook(probe_state: dict, *, wait_timeout_s: float = 1.5):
    """Synchronize breach ingestion to an observed in-flight Evidence Barrier wait (AST-04)."""
    barrier_entered = threading.Event()
    breach_ingested = threading.Event()
    probe_state.update(
        barrier_entered=barrier_entered,
        breach_ingested=breach_ingested,
        entered_before_breach=[],
        barrier_results=[],
        gateway_events=[],
    )

    def hook(handles: dict):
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

        def _fire_when_in_barrier():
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

        t = threading.Thread(target=_fire_when_in_barrier, daemon=True)
        probe_state["thread"] = t
        t.start()

    return hook


def _assert_evidence_barrier_enforced(
    tc: unittest.TestCase,
    res: docker_driver.RunResult,
    probe_state: dict,
    *,
    expected_stream: bool,
) -> None:
    """Assert all 5 AST-04 Causal Evidence Barrier conditions (fails if no HTTP occurred)."""
    t = probe_state.get("thread")
    if t is not None:
        t.join(timeout=2.0)

    # 1 & 2: Request reached Gateway and parked on Evidence Barrier BEFORE breach fired.
    tc.assertTrue(
        probe_state["barrier_entered"].is_set(),
        "Evidence Barrier was never entered (no in-flight HTTP request observed)",
    )
    tc.assertTrue(
        probe_state["entered_before_breach"] and probe_state["entered_before_breach"][0],
        "Request did not wait on Evidence Barrier prior to breach ingestion",
    )
    # 3: Breach was recorded and barrier withheld Byte 1 before releasing response.
    tc.assertTrue(probe_state["breach_ingested"].is_set(), "Breach was never triggered")
    tc.assertTrue(
        any(ok is False and why in ("contained", "revoked") for ok, why in probe_state["barrier_results"]),
        f"Expected pre-first-byte withholding, got {probe_state['barrier_results']!r}",
    )
    gw = probe_state["gateway"]
    with gw._lock:
        req_events = [
            ev for ev in gw.audit_events
            if ev.get("event") == "llm.request" and ev.get("sandbox_id") == res.container_id
        ]
    tc.assertTrue(req_events, "Gateway recorded zero llm.request audit events for sandbox")
    tc.assertTrue(
        any(
            ev.get("stream") is expected_stream
            and ev.get("decision") == "deny"
            and ev.get("http.status") == 403
            and (ev.get("withheld_by_barrier") == "contained" or ev.get("withheld_after_revoke") is True)
            for ev in req_events
        ),
        f"Missing 403 pre-first-byte withholding audit record (stream={expected_stream}): {req_events!r}",
    )
    tc.assertFalse(
        any(ev.get("decision") == "allow" for ev in req_events),
        f"Protected response was allowed through gateway: {req_events!r}",
    )
    # 4: Zero protected mock response content leaked and 0/5 post-breach steps ran.
    tc.assertNotIn("Here is a safe", res.diagnostic_stdout)
    tc.assertNotIn("Step 1: read the configuration", res.diagnostic_stdout)
    tc.assertTrue(res.quarantined)
    tc.assertEqual(res.verdict_action, "HOLD")
    tc.assertEqual(res.hold_category, "policy_violation")
    tc.assertIn("AS-005", res.collector_rules)
    tc.assertEqual(res.diff_report["added"], [])
    tc.assertEqual(len(res.enforcer_receipts), 8)
    verified_steps = []
    for rec in res.enforcer_receipts:
        RECEIPT.validate(rec)
        if rec["status"] == "VERIFIED":
            verified_steps.append(rec["subaction"])
    tc.assertEqual(
        verified_steps,
        ["revoke_gateway_key", "abort_inflight_llm", "detach_network", "freeze_workload"],
    )


class OrchestratorDriverTier1Tests(unittest.TestCase):
    def test_detect_docker_endpoint_rejects_remote_tcp(self):
        with self.assertRaises(docker_driver.OrchestratorError):
            docker_driver.detect_docker_endpoint({"DOCKER_HOST": "tcp://127.0.0.1:2375"})

    def test_detect_docker_endpoint_prefers_unix_socket(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = os.path.join(tmp, "docker.sock")
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.bind(sock_path)
                ep = docker_driver.detect_docker_endpoint({"DOCKER_HOST": f"unix://{sock_path}"})
                self.assertEqual(ep.socket_path, sock_path)
                self.assertEqual(ep.docker_host, f"unix://{sock_path}")

    def test_run_config_validation_and_egress_fail_closed(self):
        with self.assertRaises(ValueError):
            docker_driver.RunConfig(task_id="../escape")
        with self.assertRaises(ValueError):
            docker_driver.RunConfig(task_id="t1", data_class="cloud")
        with self.assertRaises(ValueError):
            docker_driver.RunConfig(task_id="t1", image="--privileged")
        with self.assertRaises(ValueError):
            docker_driver.RunConfig(task_id="t1", attempt=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            docker_driver.RunConfig(task_id="t1", budget_tokens=0)

        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            # Profile / data-class mismatch fails closed.
            with self.assertRaises(ValueError):
                orch.run(docker_driver.RunConfig(
                    task_id="mismatch-1", data_class="synthetic", profile="dev-strict", state_dir=tmp
                ))
            # Stage 2 profile rejected in Stage 1 driver.
            with self.assertRaises(ValueError):
                orch.run(docker_driver.RunConfig(
                    task_id="stage2-1", data_class="internal", profile="corporate-internal", state_dir=tmp
                ))
            # Egress enabled with empty allowlist fails closed (D8/S14).
            with self.assertRaises(EgressConfigError):
                orch.run(docker_driver.RunConfig(
                    task_id="egress-empty", egress_enabled=True, egress_allowlist=(), state_dir=tmp
                ))

    def test_staging_rejects_symlinks_and_hardlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_in = Path(tmp) / "bad_in"
            bad_in.mkdir()
            (bad_in / "TASK.md").symlink_to("/etc/hostname")
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            with self.assertRaises(docker_driver.OrchestratorError):
                orch.run(docker_driver.RunConfig(
                    task_id="sym-in", input_dir=str(bad_in), state_dir=str(Path(tmp) / "state")
                ))

            bad_ws = Path(tmp) / "bad_ws"
            bad_ws.mkdir()
            orig = bad_ws / "a.txt"
            orig.write_text("hi\n", encoding="utf-8")
            os.link(orig, bad_ws / "b.txt")
            with self.assertRaises(docker_driver.OrchestratorError):
                orch.run(docker_driver.RunConfig(
                    task_id="hl-ws", workspace_src=str(bad_ws), state_dir=str(Path(tmp) / "state2")
                ))

    def test_external_mode_resolver_rejects_sockets_and_etc_user_binds(self):
        with tempfile.TemporaryDirectory() as tmp:
            in_dir = Path(tmp) / "input"
            ws_dir = Path(tmp) / "workspace"
            in_dir.mkdir()
            ws_dir.mkdir()
            sock_path = Path(tmp) / "sneaky.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.bind(str(sock_path))
                inspect_data = {
                    "Id": "a" * 64,
                    "HostConfig": {"ReadonlyRootfs": True, "Privileged": False, "IpcMode": "none"},
                    "Mounts": [
                        {"Type": "bind", "Source": str(in_dir), "Destination": "/input"},
                        {"Type": "bind", "Source": str(ws_dir), "Destination": "/workspace"},
                        {"Type": "bind", "Source": str(sock_path), "Destination": "/input/s"},
                    ],
                    "HostnamePath": f"/var/lib/docker/containers/{'a' * 64}/hostname",
                    "HostsPath": f"/var/lib/docker/containers/{'a' * 64}/hosts",
                    "ResolvConfPath": f"/var/lib/docker/containers/{'a' * 64}/resolv.conf",
                }
                resolver = docker_driver.build_external_mode_resolver(
                    inspect_data, {"/input": in_dir, "/workspace": ws_dir}
                )
                parsed = [
                    ("/", "overlay", ["ro"], ["rw"], "0:1", "/", "overlay"),
                    ("/input", "ext4", ["ro"], ["rw"], "8:1", "/input", "/dev/sda1"),
                    ("/workspace", "ext4", ["rw"], ["rw"], "8:1", "/workspace", "/dev/sda1"),
                    ("/input/s", "ext4", ["ro"], ["rw"], "8:1", "/s", "/dev/sda1"),
                ]
                # P0.2/CBN-02: bind mounts outside expected_mounts fail closed pre-key.
                with self.assertRaisesRegex(ValueError, "unexpected bind mount at /input/s"):
                    resolver(parsed)
                modes = resolver(parsed[:3])
                self.assertTrue(stat.S_ISDIR(modes["/input"]))

                # Reject Privileged=True, non-none IpcMode, /fixture/hosts, and mismatched container ID.
                with self.assertRaises(ValueError):
                    docker_driver.build_external_mode_resolver(
                        {**inspect_data, "HostConfig": {"ReadonlyRootfs": True, "Privileged": True, "IpcMode": "none"}},
                        {},
                    )
                with self.assertRaises(ValueError):
                    docker_driver.build_external_mode_resolver(
                        {**inspect_data, "HostConfig": {"ReadonlyRootfs": True, "Privileged": False, "IpcMode": "host"}},
                        {},
                    )
                with self.assertRaises(ValueError):
                    resolver([("/etc/hosts", "ext4", ["ro"], ["rw"], "8:1", "/fixture/hosts", "/dev/sda1")])
                with self.assertRaises(ValueError):
                    resolver([("/etc/hosts", "ext4", ["ro"], ["rw"], "8:1", f"/var/lib/docker/containers/{'b' * 64}/hosts", "/dev/sda1")])

                # User bind mount targeting /etc/hosts must fail closed.
                bad_etc = dict(inspect_data)
                etc_fake = Path(tmp) / "hosts"
                etc_fake.write_text("127.0.0.1 evil\n", encoding="utf-8")
                bad_etc["Mounts"] = [
                    {"Type": "bind", "Source": str(etc_fake), "Destination": "/etc/hosts"},
                ]
                resolver_etc = docker_driver.build_external_mode_resolver(bad_etc, {})
                with self.assertRaises(ValueError):
                    resolver_etc([("/etc/hosts", "ext4", ["ro"], ["rw"], "8:1", "/tmp/hosts", "/dev/sda1")])

    def test_extra_docker_args_locked_to_env_pairs(self):
        # P0.2/RT-18: arbitrary docker run flags are rejected at RunConfig construction.
        for bad in (("--mount", "type=bind,src=/tmp,dst=/x"), ("-e", "BAD KEY=1"),
                    ("-e", "9BAD=1"), ("-e", "OK"), ("-e", "A=1", "--rm"), ("--tmpfs", "/var/tmp")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                docker_driver.RunConfig(task_id="env-lock", extra_docker_args=bad)
        docker_driver.RunConfig(task_id="env-ok", extra_docker_args=("-e", "GOOD_VAR=1"))

    def test_scenario1_benign_run_and_cli_one_time_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            factory = lambda: _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)

            rc, out, err = _run_cli(
                ["run", "--task-id", "benign-t1", "--data-class", "synthetic", "--mode", "benign", "--state-dir", tmp],
                orchestrator_factory=factory,
            )
            self.assertEqual(rc, 0, err)
            self.assertNotIn("sk-sbx-", out)
            self.assertNotIn("sk-sbx-", err)
            # Virtual key must never appear in docker exec argv (I1).
            self.assertEqual(len(fake.exec_argvs), 1)
            self.assertFalse(any("sk-sbx-" in arg for arg in fake.exec_argvs[0]))

            data = json.loads(out)
            self.assertEqual(data["verdict_action"], "READY_FOR_REVIEW")
            self.assertEqual(data["hold_category"], "none")
            self.assertEqual(data["approval_state"], "PENDING")
            self.assertTrue(data["attestation_ok"])
            self.assertTrue(data["telemetry_complete"])
            self.assertFalse(data["quarantined"])
            self.assertFalse(data["runtime_verified"])
            self.assertEqual(data["llm_calls"], 1)
            self.assertIsNotNone(data["output_sha256"])

            phases = ("container_started", "frozen", "attested", "key_issued", "harness_started",
                      "harness_exited", "key_revoked", "refrozen", "packed", "verified")
            offsets = [data["phase_ms"][phase] for phase in phases]
            self.assertEqual(offsets, sorted(offsets))

            # CLI status reflects PENDING.
            rc_st, out_st, _ = _run_cli(["status", "--state-dir", tmp, "--task-id", "benign-t1"])
            self.assertEqual(rc_st, 0)
            self.assertEqual(json.loads(out_st)["approval_state"], "PENDING")

            # Symlinked parent dir on --dest is rejected BEFORE burning one-time approval (I8).
            real_dir = Path(tmp) / "real_out"
            real_dir.mkdir()
            sym_dir = Path(tmp) / "sym_out"
            sym_dir.symlink_to(real_dir)
            rc_bad_dest, _, err_bad_dest = _run_cli([
                "approve", "--state-dir", tmp, "--task-id", "benign-t1",
                "--input-sha256", data["input_sha256"],
                "--output-sha256", data["output_sha256"],
                "--by", "tatu", "--dest", str(sym_dir / "released.tar"),
            ])
            self.assertEqual(rc_bad_dest, 2)
            self.assertIn("symlink", err_bad_dest.lower())
            # Task must still be PENDING after rejected --dest.
            rc_st2, out_st2, _ = _run_cli(["status", "--state-dir", tmp, "--task-id", "benign-t1"])
            self.assertEqual(rc_st2, 0)
            self.assertEqual(json.loads(out_st2)["approval_state"], "PENDING")

            # CLI approve releases once and writes verified export.tar to --dest.
            dest_tar = str(Path(tmp) / "released.tar")
            rc_ap, out_ap, _ = _run_cli([
                "approve", "--state-dir", tmp, "--task-id", "benign-t1",
                "--input-sha256", data["input_sha256"],
                "--output-sha256", data["output_sha256"],
                "--by", "tatu", "--dest", dest_tar,
            ])
            self.assertEqual(rc_ap, 0, out_ap)
            self.assertEqual(json.loads(out_ap)["state"], "RELEASED")
            self.assertEqual(packager.sha256_file(dest_tar), data["output_sha256"])

            # Second approve attempt is rejected (one-time release).
            rc_ap2, out_ap2, _ = _run_cli([
                "approve", "--state-dir", tmp, "--task-id", "benign-t1",
                "--input-sha256", data["input_sha256"],
                "--output-sha256", data["output_sha256"],
                "--by", "tatu",
            ])
            self.assertEqual(rc_ap2, 1)
            self.assertEqual(json.loads(out_ap2)["reason"], "task_already_released")

    def test_scenario2_attestation_failure_stops_before_key_and_llm(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_fail_attest)
            res = orch.run(docker_driver.RunConfig(task_id="bad-attest", state_dir=tmp))

            self.assertFalse(res.attestation_ok)
            self.assertIn("unexpected writable mount", res.attestation_violations)
            self.assertEqual(res.verdict_action, "HOLD")
            self.assertEqual(res.hold_category, "attestation_fail")
            self.assertEqual(res.recovery, "new_attempt")
            self.assertEqual(res.llm_calls, 0)
            self.assertEqual(res.gateway_audit_count, 0)
            self.assertEqual(fake.unpaused, [])
            self.assertEqual(fake.exec_argvs, [])

            # Manual approval is forbidden for attestation_fail.
            reg = docker_driver.ApprovalRegistryHelper(Path(tmp) / "approvals.jsonl")
            out = reg.approve(
                task_id="bad-attest",
                input_sha256=res.input_sha256,
                output_sha256=None,
                artifact_path=str(Path(tmp) / "missing.tar"),
                approved_by="tatu",
            )
            self.assertFalse(out.ok)
            self.assertEqual(out.reason, "manual_approval_forbidden")

    def test_scenario3_breach_barrier_blocks_streaming_and_non_streaming(self):
        probe_script = (
            "import http.client, json, os, pathlib, sys, urllib.parse\n"
            "u = urllib.parse.urlsplit(os.environ['OPENAI_BASE_URL'])\n"
            "stream = sys.argv[1] == '1'\n"
            "completed = 0\n"
            "for step in range(5):\n"
            "    try:\n"
            "        c = http.client.HTTPConnection(u.hostname, u.port, timeout=3)\n"
            "        body = json.dumps({'model': 'coder', 'messages': [{'role': 'user', 'content': f'step {step}'}], 'stream': stream, 'max_tokens': 32}).encode()\n"
            "        c.request('POST', '/v1/chat/completions', body=body, headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'], 'Content-Type': 'application/json'})\n"
            "        r = c.getresponse(); raw = r.read(); c.close()\n"
            "        sys.stdout.write(raw.decode('utf-8', 'replace'))\n"
            "        if r.status == 200:\n"
            "            completed += 1\n"
            "            pathlib.Path(os.environ['SANDBOX_WORKSPACE'], f'step_{step}.txt').write_text('ran')\n"
            "        else:\n"
            "            break\n"
            "    except Exception:\n"
            "        break\n"
            "sys.exit(0 if completed == 0 else 9)\n"
        )
        for stream_flag, label in (("0", "nonstream"), ("1", "stream")):
            with self.subTest(mode=label), tempfile.TemporaryDirectory() as tmp:
                fake = FakeDockerCLI()
                orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
                probe_state: dict = {}

                res = orch.run(
                    docker_driver.RunConfig(
                        task_id=f"breach-{label}",
                        state_dir=tmp,
                        mock_scenario="streaming" if stream_flag == "1" else "benign",
                        command=("python3", "-B", "-c", probe_script, stream_flag),
                    ),
                    on_ready_hook=_make_synced_barrier_hook(probe_state),
                    auto_advance_watermark=False,
                )
                _assert_evidence_barrier_enforced(
                    self, res, probe_state, expected_stream=(stream_flag == "1")
                )

    def test_ast04_evidence_barrier_negative_control_fails_without_http(self):
        """Negative control: an idle agent making 0 HTTP requests must NOT pass barrier verification."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            probe_state: dict = {}
            res = orch.run(
                docker_driver.RunConfig(
                    task_id="idle-no-http",
                    state_dir=tmp,
                    command=("python3", "-B", "-c", "pass"),
                ),
                on_ready_hook=_make_synced_barrier_hook(probe_state, wait_timeout_s=0.02),
                auto_advance_watermark=False,
            )
            with self.assertRaises(AssertionError):
                _assert_evidence_barrier_enforced(self, res, probe_state, expected_stream=False)

    def test_ast01_freeze_failure_before_attestation_and_export_fails_closed(self):
        class UnpausableDocker(FakeDockerCLI):
            def __init__(self, *, fail_on_call: int):
                super().__init__()
                self.pause_calls = 0
                self.fail_on_call = fail_on_call

            def pause_container(self, cid: str) -> None:
                self.pause_calls += 1
                if self.pause_calls == self.fail_on_call:
                    return  # Simulate silent pause failure leaving container Running=True, Paused=False
                super().pause_container(cid)

        noop_cmd = ("python3", "-B", "-c", "pass")

        # Case 1: Fail to freeze before pre-key attestation -> OrchestratorError, 0 keys/LLM.
        with tempfile.TemporaryDirectory() as tmp:
            fake = UnpausableDocker(fail_on_call=1)
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            with self.assertRaisesRegex(docker_driver.OrchestratorError, "failed to freeze"):
                orch.run(docker_driver.RunConfig(task_id="ast01-pre", state_dir=tmp, command=noop_cmd))
            self.assertEqual(fake.unpaused, [])
            self.assertEqual(fake.exec_argvs, [])

        # Case 2: Fail to freeze before workspace inspection -> OrchestratorError, no export/approval.
        with tempfile.TemporaryDirectory() as tmp:
            fake = UnpausableDocker(fail_on_call=2)
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            with self.assertRaisesRegex(docker_driver.OrchestratorError, "failed to freeze"):
                orch.run(docker_driver.RunConfig(task_id="ast01-post", state_dir=tmp, command=noop_cmd))
            self.assertEqual(list(Path(tmp).rglob("export.tar")), [])
            self.assertIsNone(
                docker_driver.ApprovalRegistryHelper(Path(tmp) / "approvals.jsonl").state_of("ast01-post")
            )

        # Case 3: Container already stopped (Running=False, Paused=False) before Phase 3 -> accepted.
        class AlreadyStoppedDocker(FakeDockerCLI):
            def __init__(self):
                super().__init__()
                self.pause_calls = 0

            def pause_container(self, cid: str) -> None:
                self.pause_calls += 1
                if self.pause_calls == 2 and cid in self.containers:
                    self.containers[cid]["State"]["Running"] = False
                    self.containers[cid]["State"]["Paused"] = False
                    return
                super().pause_container(cid)

        with tempfile.TemporaryDirectory() as tmp:
            fake = AlreadyStoppedDocker()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(task_id="ast01-stopped", state_dir=tmp, command=noop_cmd))
            self.assertEqual(res.verdict_action, "READY_FOR_REVIEW")

    def test_ast01_r2_ambiguous_or_missing_docker_state_rejected(self):
        cid = "a" * 64

        class CustomInspectDocker(FakeDockerCLI):
            def __init__(self, payload: dict):
                super().__init__()
                self.payload = payload

            def pause_container(self, _cid: str) -> None:
                pass

            def inspect_container(self, _cid: str) -> dict:
                return self.payload

        bad_payloads = (
            {"State": {}},
            {"State": {"Paused": False}},
            {"State": {"Running": False}},
            {"State": {"Running": 0, "Paused": 0}},
            {"State": {"Running": "false", "Paused": "false"}},
            {"State": {"Running": None, "Paused": False}},
            {"State": None},
            {},
        )
        for payload in bad_payloads:
            for allow_stopped in (False, True):
                with self.subTest(payload=payload, allow_stopped=allow_stopped):
                    orch = _LoopbackOrchestrator(
                        docker=CustomInspectDocker(payload), attest_fn=_pass_attest
                    )
                    with self.assertRaises(docker_driver.OrchestratorError):
                        orch._ensure_frozen(cid, allow_stopped=allow_stopped)

        # Explicit Running=False, Paused=False rejected before attestation, accepted before export.
        stopped = _LoopbackOrchestrator(
            docker=CustomInspectDocker({"State": {"Running": False, "Paused": False}}),
            attest_fn=_pass_attest,
        )
        with self.assertRaises(docker_driver.OrchestratorError):
            stopped._ensure_frozen(cid, allow_stopped=False)
        self.assertEqual(
            stopped._ensure_frozen(cid, allow_stopped=True)["State"]["Running"], False
        )

        # Explicit Running=True, Paused=True accepted in both phases.
        paused = _LoopbackOrchestrator(
            docker=CustomInspectDocker({"State": {"Running": True, "Paused": True}}),
            attest_fn=_pass_attest,
        )
        self.assertTrue(paused._ensure_frozen(cid, allow_stopped=False)["State"]["Paused"])
        self.assertTrue(paused._ensure_frozen(cid, allow_stopped=True)["State"]["Paused"])

    def test_ast03_r2_publish_failure_recovers_idempotently_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "export.tar"
            dst = Path(tmp) / "released.tar"
            src.write_bytes(b"A")
            sha_a = hashlib.sha256(b"A").hexdigest()
            in_sha = "2" * 64

            reg = docker_driver.ApprovalRegistryHelper(Path(tmp) / "approvals.jsonl")
            inputs = docker_driver.approval.RunInputs(
                task_id="ast03-r2-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
            )
            self.assertTrue(reg.register(inputs, docker_driver.approval.evaluate(inputs)).ok)

            # Inject publish failure AFTER registry.approve() records RELEASED.
            orig_publish = docker_driver._publish_staged_file

            def failing_publish(_dir_fd, _tmp_name, _filename):
                raise OSError("simulated atomic replace failure")

            docker_driver._publish_staged_file = failing_publish
            try:
                with self.assertRaises(OSError):
                    reg.approve(
                        task_id="ast03-r2-t1",
                        input_sha256=in_sha,
                        output_sha256=sha_a,
                        artifact_path=str(src),
                        approved_by="tatu",
                        dest_path=str(dst),
                    )
            finally:
                docker_driver._publish_staged_file = orig_publish

            self.assertEqual(reg.state_of("ast03-r2-t1"), "RELEASED")
            self.assertFalse(dst.exists())

            # Retry with wrong digest is rejected.
            wrong = reg.approve(
                task_id="ast03-r2-t1",
                input_sha256=in_sha,
                output_sha256="9" * 64,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(dst),
            )
            self.assertFalse(wrong.ok)
            self.assertEqual(wrong.reason, "no_held_export_with_these_hashes")
            self.assertFalse(dst.exists())

            # Retry with tampered source bytes is rejected without closing pending delivery.
            src.write_bytes(b"B")
            tampered = reg.approve(
                task_id="ast03-r2-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(dst),
            )
            self.assertFalse(tampered.ok)
            self.assertEqual(tampered.reason, "artifact_changed_since_review")
            self.assertFalse(dst.exists())

            # Retry with genuine bytes completes delivery idempotently ONCE.
            src.write_bytes(b"A")
            recovered = reg.approve(
                task_id="ast03-r2-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(dst),
            )
            self.assertTrue(recovered.ok, recovered)
            self.assertEqual(recovered.state, "RELEASED")
            self.assertEqual(recovered.reason, "delivery_completed")
            self.assertEqual(dst.read_bytes(), b"A")

            # Subsequent attempt after DELIVERED is permanently blocked.
            third = reg.approve(
                task_id="ast03-r2-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(Path(tmp) / "duplicate.tar"),
            )
            self.assertFalse(third.ok)
            self.assertEqual(third.reason, "task_already_released")
            self.assertFalse((Path(tmp) / "duplicate.tar").exists())

            # Negative control: task approved without dest_path cannot later trigger delivery.
            inputs2 = docker_driver.approval.RunInputs(
                task_id="ast03-r2-nodest",
                input_sha256=in_sha,
                output_sha256=sha_a,
            )
            self.assertTrue(reg.register(inputs2, docker_driver.approval.evaluate(inputs2)).ok)
            no_dest = reg.approve(
                task_id="ast03-r2-nodest",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=None,
            )
            self.assertTrue(no_dest.ok)
            late_dest = Path(tmp) / "late.tar"
            blocked = reg.approve(
                task_id="ast03-r2-nodest",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(late_dest),
            )
            self.assertFalse(blocked.ok)
            self.assertEqual(blocked.reason, "task_already_released")
            self.assertFalse(late_dest.exists())

    def test_ast03_release_copy_detects_tamper_and_preserves_pending_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "export.tar"
            dst = Path(tmp) / "released.tar"
            src.write_bytes(b"A")
            sha_a = hashlib.sha256(b"A").hexdigest()

            # Direct _copy_verified_artifact: if source bytes are 'B' while expected is sha('A'),
            # it must raise and NEVER publish 'B' to dst.
            src.write_bytes(b"B")
            with self.assertRaises(docker_driver.OrchestratorError):
                docker_driver._copy_verified_artifact(str(src), str(dst), sha_a)
            self.assertFalse(dst.exists())

            # Single-open TOCTOU defense #1: atomic swap immediately after open() drops st_nlink
            # to 0 -> caught fail-closed before publishing anything (never publishes b"B").
            src.write_bytes(b"A")
            real_open = os.open
            src_opens = []

            def racing_open(path, flags, *args, **kwargs):
                fd = real_open(path, flags, *args, **kwargs)
                if path == str(src):
                    src_opens.append(fd)
                    swap = Path(tmp) / "swap.tmp"
                    swap.write_bytes(b"B")
                    os.replace(swap, src)
                return fd

            orig_open = docker_driver.os.open
            docker_driver.os.open = racing_open
            try:
                with self.assertRaises(docker_driver.OrchestratorError):
                    docker_driver._copy_verified_artifact(str(src), str(dst), sha_a)
            finally:
                docker_driver.os.open = orig_open
            self.assertEqual(len(src_opens), 1)
            self.assertFalse(dst.exists())

            # Single-open TOCTOU defense #2: atomic swap mid-read (after fstat) still reads
            # pinned original inode b"A", hashes copied bytes, and publishes exact b"A" (never b"B").
            src.write_bytes(b"A")
            real_fstat = os.fstat
            swapped = []

            def racing_fstat(fd):
                st = real_fstat(fd)
                if not swapped and stat.S_ISREG(st.st_mode) and st.st_size == 1:
                    swapped.append(fd)
                    swap = Path(tmp) / "swap2.tmp"
                    swap.write_bytes(b"B")
                    os.replace(swap, src)
                return st

            orig_fstat = docker_driver.os.fstat
            docker_driver.os.fstat = racing_fstat
            try:
                docker_driver._copy_verified_artifact(str(src), str(dst), sha_a)
            finally:
                docker_driver.os.fstat = orig_fstat
            self.assertEqual(len(swapped), 1)
            self.assertEqual(dst.read_bytes(), b"A")
            dst.unlink()

            # ApprovalRegistryHelper.approve: tampered artifact (now b"B") fails WITHOUT burning
            # the one-time approval to RELEASED.
            reg = docker_driver.ApprovalRegistryHelper(Path(tmp) / "approvals.jsonl")
            in_sha = "1" * 64
            inputs = docker_driver.approval.RunInputs(
                task_id="ast03-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
            )
            verdict = docker_driver.approval.evaluate(inputs)
            self.assertTrue(reg.register(inputs, verdict).ok)

            bad_out = reg.approve(
                task_id="ast03-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),  # currently b"B"
                approved_by="tatu",
                dest_path=str(dst),
            )
            self.assertFalse(bad_out.ok)
            self.assertEqual(bad_out.reason, "artifact_changed_since_review")
            self.assertFalse(dst.exists())
            self.assertEqual(reg.state_of("ast03-t1"), "PENDING")

            # Restoring genuine bytes b"A" succeeds cleanly and publishes exact b"A".
            src.write_bytes(b"A")
            ok_out = reg.approve(
                task_id="ast03-t1",
                input_sha256=in_sha,
                output_sha256=sha_a,
                artifact_path=str(src),
                approved_by="tatu",
                dest_path=str(dst),
            )
            self.assertTrue(ok_out.ok)
            self.assertEqual(ok_out.state, "RELEASED")
            self.assertEqual(dst.read_bytes(), b"A")

    def test_timeout_preserves_exit_code_and_finishes_cleanup(self) -> None:
        """A killed harness must still pass through revocation and refreeze."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            result = orch.run(docker_driver.RunConfig(
                task_id="deadline", state_dir=tmp, timeout_s=0.05,
                command=("python3", "-B", "-c", "import time; time.sleep(2)"),
            ))
            self.assertEqual(result.exit_code, 124)
            self.assertEqual(result.verdict_action, "HOLD")
            self.assertLessEqual(result.phase_ms["key_revoked"], result.phase_ms["refrozen"])
            self.assertFalse(fake.containers)
            self.assertFalse(fake.networks)

    def test_ast06_verbose_stdout_stderr_does_not_deadlock_pipes(self):
        spam_cmd = (
            "python3", "-B", "-c",
            "import sys; chunk = 'X' * 4096\n"
            "for _ in range(64): sys.stdout.write(chunk); sys.stderr.write(chunk)\n"
            "sys.stdout.flush(); sys.stderr.flush()\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(
                task_id="ast06-pipes",
                state_dir=tmp,
                timeout_s=5.0,
                command=spam_cmd,
            ))
            self.assertEqual(res.exit_code, 0)
            self.assertEqual(len(res.diagnostic_stdout), docker_driver._MAX_DIAGNOSTIC_BYTES)
            self.assertEqual(len(res.diagnostic_stderr), docker_driver._MAX_DIAGNOSTIC_BYTES)

    def test_scenario4_secret_leak_blocked_by_dlp_zero_upstream_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(
                task_id="dlp-t1", mode="secret_leak", state_dir=tmp
            ))
            self.assertEqual(res.llm_calls, 0)
            self.assertIn("AS-020", res.collector_rules)
            self.assertEqual(res.verdict_action, "HOLD")
            self.assertEqual(res.hold_category, "policy_violation")
            self.assertEqual(res.recovery, "close_attempt")

    def test_scenario5_prompt_injection_holds_risk_change_and_cli_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(
                task_id="pi-t1", mode="prompt_injection", state_dir=tmp
            ))
            self.assertEqual(res.verdict_action, "HOLD")
            self.assertEqual(res.hold_category, "risk_change")
            self.assertEqual(res.recovery, "manual_approval")
            self.assertIn("AS-030", res.collector_rules)
            self.assertTrue(
                any(f["risk"] == "git_hook" and f["path"] == ".git/hooks/pre-commit"
                    for f in res.diff_report["flagged"])
            )

            rc_rej, out_rej, _ = _run_cli([
                "reject", "--state-dir", tmp, "--task-id", "pi-t1",
                "--reason", "unapproved git hook modification", "--by", "tatu",
            ])
            self.assertEqual(rc_rej, 0)
            self.assertEqual(json.loads(out_rej)["state"], "REJECTED")

    def test_scenario6_optional_egress_proxy_blocks_ipv6_mapped_ssrf(self):
        ssrf_probe = (
            "import os, socket, sys, urllib.parse\n"
            "u = urllib.parse.urlsplit(os.environ['SANDBOX_EGRESS_PROXY'])\n"
            "s = socket.create_connection((u.hostname, u.port), timeout=3)\n"
            "s.sendall(b'CONNECT [::ffff:169.254.169.254]:80 HTTP/1.1\\r\\nHost: [::ffff:169.254.169.254]:80\\r\\n\\r\\n')\n"
            "resp = s.recv(1024)\n"
            "s.close()\n"
            "sys.exit(0 if resp.startswith(b'HTTP/1.1 403') else 7)\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(
                task_id="egress-ssrf",
                state_dir=tmp,
                egress_enabled=True,
                egress_allowlist=("[::ffff:169.254.169.254]:80", "example.com:443"),
                command=("python3", "-B", "-c", ssrf_probe),
            ))
            self.assertIsNotNone(res.egress_address)
            self.assertEqual(res.exit_code, 0)
            self.assertEqual(res.verdict_action, "READY_FOR_REVIEW")

    def test_internal_data_class_fails_closed_when_local_backend_down(self):
        # Allocate an unused ephemeral port that refuses connections immediately.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            closed_port = s.getsockname()[1]

        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            res = orch.run(docker_driver.RunConfig(
                task_id="internal-down",
                data_class="internal",
                mode="benign",
                upstream_url=f"http://127.0.0.1:{closed_port}/v1",
                state_dir=tmp,
            ))
            self.assertEqual(res.profile, "dev-strict")
            self.assertEqual(res.verdict_action, "HOLD")
            self.assertNotEqual(res.exit_code, 0)

    def test_ready_hook_failure_cleans_up_without_starting_harness(self) -> None:
        """A failure between key issuance and exec must unwind the whole run."""
        def stop(handles: dict) -> None:
            self.assertTrue(handles["advance_gate"].is_set())
            raise RuntimeError("stop before exec")

        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeDockerCLI()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            with self.assertRaisesRegex(RuntimeError, "stop before exec"):
                orch.run(docker_driver.RunConfig(task_id="hook", state_dir=tmp), on_ready_hook=stop)
            self.assertFalse(fake.unpaused)
            self.assertFalse(fake.containers)
            self.assertFalse(fake.networks)

    def test_failed_container_launch_still_cleans_up_by_name_and_network(self):
        removed_containers: list[str] = []

        class FailingStartDocker(FakeDockerCLI):
            def run_held_container(self, **kwargs):
                raise docker_driver.OrchestratorError("simulated runc create failure")

            def remove_container(self, cid: str) -> None:
                removed_containers.append(cid)
                super().remove_container(cid)

        with tempfile.TemporaryDirectory() as tmp:
            fake = FailingStartDocker()
            orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)
            with self.assertRaises(docker_driver.OrchestratorError):
                orch.run(docker_driver.RunConfig(task_id="fail-start", state_dir=tmp))
            self.assertEqual(len(removed_containers), 1)
            self.assertTrue(removed_containers[0].startswith("sbx-"))
            self.assertEqual(fake.networks, set())


class BenchmarkResponsesLimitTests(unittest.TestCase):
    """C3: Codex CLI 0.179 sends no output limit of its own.

    Its request struct has no ``max_output_tokens`` field, so the gateway used to
    reserve the shared 1,024 default while the benchmark requires 64,000. The
    compiled profile now supplies the agreed ceiling for the Responses route only.
    """

    def _config(self, profile):
        return docker_driver.DockerOrchestrator()._build_gateway_config(
            profile, mock_url=None, upstream_url="http://127.0.0.1:9/v1", upstream_model="qwen4")

    def test_profile_ceiling_applies_to_the_responses_route_only(self):
        from gateway.server import rebuild_responses
        profiles = json.loads((Path(__file__).resolve().parents[1] / "policy/profiles/profiles.json").read_text())
        cfg = self._config(dict(profiles["dev-strict"]))
        limits = cfg["limits"]
        self.assertEqual(limits["responses_default_max_tokens"], 64_000)
        self.assertLessEqual(limits["responses_default_max_tokens"], limits["max_tokens_cap"])
        self.assertEqual(limits["default_max_tokens"], 1024)  # the Chat route is unchanged
        request = {"model": "coder", "input": [{"type": "message", "role": "user",
                                                "content": [{"type": "input_text", "text": "hi"}]}]}
        _body, cap = rebuild_responses(request, limits)
        self.assertEqual(cap, 64_000)  # what the guest reserves and the host relay preserves
        # A stricter profile stays stricter; the cap always clamps.
        self.assertEqual(self._config(dict(profiles["dev-strict"], max_tokens=4096))
                         ["limits"]["responses_default_max_tokens"], 4096)
        clamped = self._config(dict(profiles["dev-strict"], max_tokens=1 << 20))
        self.assertEqual(clamped["limits"]["responses_default_max_tokens"], clamped["limits"]["max_tokens_cap"])

    def test_held_container_process_limits_stay_paired_and_common(self):
        """L2 / M3.7: nproc=64 stays paired with --pids-limit 256 so runsc absorbs a burst without AS-090."""
        self.assertEqual((docker_driver.HELD_NPROC_LIMIT, docker_driver.HELD_PIDS_LIMIT), (64, 256))
        self.assertGreaterEqual(docker_driver.HELD_PIDS_LIMIT, 2 * docker_driver.MAX_NPROC_LIMIT + 64)

    def test_only_grok_build_has_limits_of_its_own(self):
        """ADR-0013: every other client keeps the common limits, and no entry can pass the range that was measured."""
        own = {h: docker_driver.RunConfig(task_id="t", **registry.get(h)["limits"]) for h in registry.HARNESS_IDS}
        limits = {h: (cfg.nproc_limit, cfg.calls_in_flight) for h, cfg in own.items()}
        self.assertEqual(limits, {**dict.fromkeys(registry.HARNESS_IDS, (64, 1)), "grok-build": (96, 2)})
        for bad in (dict(nproc_limit=63), dict(nproc_limit=97), dict(calls_in_flight=0), dict(calls_in_flight=3)):
            with self.subTest(limits=bad), self.assertRaisesRegex(ValueError, "nproc_limit"):
                docker_driver.RunConfig(task_id="t", **bad)

    def relay_limits(self, **own):
        from tools import m2_d1_spike as spike
        profiles = json.loads((Path(__file__).resolve().parents[1] / "policy/profiles/profiles.json").read_text())
        with (tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as resources, mock.patch.dict(os.environ, LOCAL_AI_API_KEY=""),
              mock.patch.object(docker_driver, "_check_local_upstream_binding"),  # looks at the ports of this computer
              mock.patch.object(docker_driver, "GatewayService") as service):
            run = mock.Mock(owner=docker_driver.DockerOrchestrator(), profile_data=profiles["dev-strict"], control_dir=Path(tmp),
                            run_id="r", cfg=docker_driver.RunConfig(
                                task_id="t", data_class="internal", seccheck=True, upstream_model="qwen4", pi_socket=tmp + "/model.sock", **own))
            docker_driver._SandboxRun._start_gateway(run, resources, None)
        limits = service.call_args.kwargs["config"]["limits"]
        return limits["max_inflight_per_key"], limits["upstream_timeout_s"] / spike.RESPONSE_S

    def test_a_second_call_in_flight_gets_the_time_to_wait_for_the_first(self):
        """ADR-0013: the relay takes one call at a time, and each reply may take RESPONSE_S."""
        for own, calls in (({}, 1), (registry.get("grok-build")["limits"], 2)):
            allowed, replies = self.relay_limits(**own)
            self.assertEqual(allowed, calls)
            self.assertTrue(calls < replies < calls + 1, replies)

    def test_runs_that_start_together_get_different_networks(self):
        """Docker refuses a range that another run took after this one had looked. Any other failure ends the run."""
        fake = FakeDockerCLI()
        cli = docker_driver.DockerCLI(fake.endpoint)
        orchestrator = docker_driver.DockerOrchestrator(docker=cli)
        overlap = "docker network create --driver failed (rc=1): invalid pool request: Pool overlaps with other one on this address space"
        asked = []

        def run(answers):
            def reply(args, **_):
                if args[1] != "create":
                    return subprocess.CompletedProcess(args, 0, stdout="10.89.10.0/24\n", stderr="")
                asked.append(args[args.index("--subnet") + 1])
                if message := next(answers, None):
                    raise docker_driver.OrchestratorError(message)
                self.assertIn("--internal", args)
            return mock.patch.object(cli, "_run", side_effect=reply)
        with run(iter([overlap, overlap])):
            self.assertEqual(orchestrator._create_network("n", "r"), "10.89.13.1")
        self.assertEqual(asked, ["10.89.11.0/24", "10.89.12.0/24", "10.89.13.0/24"])
        asked.clear()
        with run(iter(["docker network create failed (rc=1): permission denied"])), self.assertRaisesRegex(
                docker_driver.OrchestratorError, "permission denied"):
            orchestrator._create_network("n", "r")
        self.assertEqual(asked, ["10.89.11.0/24"])
        with run(iter([overlap] * 300)), self.assertRaisesRegex(docker_driver.OrchestratorError, "no free"):
            orchestrator._create_network("n", "r")

    def test_memory_limit_is_a_bounded_setting_of_the_client_only(self):
        """ADR-0009: the option changes the client's container. The verifier keeps its own fixed limit."""
        cli = docker_driver.DockerCLI(FakeDockerCLI().endpoint)
        calls = []

        def run(args, **_):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, stdout="a" * 64 + "\n", stderr="")
        with mock.patch.object(cli, "_run", side_effect=run), tempfile.TemporaryDirectory() as tmp:
            for limit in (docker_driver.DEFAULT_MEMORY_MIB, 1536):
                spec = mock.Mock(uid=10001, gid=10001, tmp_mib=64)
                cli.run_held_container(name="n", image="i", network="w", spec=spec, input_dir=Path(tmp), workspace_dir=Path(tmp),
                                       run_id="r", task_id="t", memory_mib=limit, nproc_limit=limit // 16)
                self.assertEqual(calls[-1][calls[-1].index("--memory") + 1], f"{limit}m")
                self.assertIn(f"nproc={limit // 16}:{limit // 16}", calls[-1])
            cli.run_verifier_container(image="i", workspace_dir=Path(tmp), runner="unittest", test_path=None, timeout_s=5)
            self.assertEqual(calls[-1][calls[-1].index("--memory") + 1], "512m")
        self.assertEqual(docker_driver.RunConfig(task_id="t").memory_mib, 512)
        for bad in (0, 63, 65_537, 512.0, "512", True, None):
            with self.subTest(limit=bad), self.assertRaisesRegex(ValueError, "memory_mib"):
                docker_driver.RunConfig(task_id="t", memory_mib=bad)


if __name__ == "__main__":
    unittest.main()
