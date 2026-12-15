"""Tier-1 unit & in-process integration tests for orchestrator/docker_driver.py and cli.py.

Runs without Docker in <2 s inside `make check`, wiring real GatewayService,
MockLLMServer, Collector, Enforcer, diff_gate, packager, ApprovalRegistry,
EgressProxy, and images/sandbox-base/reference_harness.py via a fake DockerCLI.
"""
from __future__ import annotations

import contextlib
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
import time
import unittest

from egress.egress_proxy import EgressConfigError
from export import packager
from observe.wal import RECEIPT
from orchestrator import attest, cli, docker_driver

REPO_ROOT = Path(__file__).resolve().parents[1]
HARNESS_SCRIPT = str(REPO_ROOT / "images/sandbox-base/reference_harness.py")


class FakeDockerCLI:
    """In-process DockerCLI stand-in executing harness subprocesses against loopback."""

    def __init__(self, *, mode: str = "rootless"):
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
        extra_args: tuple[str, ...] = (),
    ) -> str:
        cid = (run_id * 2)[:64]
        self.containers[cid] = {
            "Id": cid,
            "Image": "sha256:" + ("a" * 64),
            "State": {"Pid": os.getpid(), "Paused": False, "Running": True},
            "NetworkSettings": {"Networks": {network: {"IPAddress": "127.0.0.1"}}},
            "HostConfig": {"ReadonlyRootfs": True},
            "Mounts": [
                {"Type": "bind", "Source": str(input_dir), "Destination": "/input", "RW": False},
                {"Type": "bind", "Source": str(workspace_dir), "Destination": "/workspace", "RW": True},
            ],
            "HostnamePath": "/var/lib/docker/containers/fake/hostname",
            "HostsPath": "/var/lib/docker/containers/fake/hosts",
            "ResolvConfPath": "/var/lib/docker/containers/fake/resolv.conf",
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
    """Subclass overriding only subnet allocation to loopback for Tier-1 tests."""

    def _allocate_subnet(self) -> tuple[str, str]:
        return "10.89.99.0/24", "127.0.0.1"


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
                    "HostConfig": {"ReadonlyRootfs": True},
                    "Mounts": [
                        {"Type": "bind", "Source": str(in_dir), "Destination": "/input"},
                        {"Type": "bind", "Source": str(ws_dir), "Destination": "/workspace"},
                        {"Type": "bind", "Source": str(sock_path), "Destination": "/input/s"},
                    ],
                    "HostnamePath": "/var/lib/docker/containers/x/hostname",
                    "HostsPath": "/var/lib/docker/containers/x/hosts",
                    "ResolvConfPath": "/var/lib/docker/containers/x/resolv.conf",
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
                modes = resolver(parsed)
                self.assertTrue(stat.S_ISSOCK(modes["/input/s"]))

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
            "        r = c.getresponse(); r.read(); c.close()\n"
            "        if r.status == 200:\n"
            "            completed += 1\n"
            "            pathlib.Path(os.environ['SANDBOX_WORKSPACE'], f'step_{step}.txt').write_text('ran')\n"
            "    except Exception:\n"
            "        pass\n"
            "sys.exit(0 if completed == 0 else 9)\n"
        )
        for stream_flag, label in (("0", "nonstream"), ("1", "stream")):
            with self.subTest(mode=label), tempfile.TemporaryDirectory() as tmp:
                fake = FakeDockerCLI()
                orch = _LoopbackOrchestrator(docker=fake, attest_fn=_pass_attest)

                def trigger_breach_on_ready(handles: dict):
                    # Hold watermark behind t_req_ns, then fire critical AS-005 breach.
                    def _fire():
                        time.sleep(0.04)
                        ev = handles["sensor_source"].emit(
                            "write_handle_acquired",
                            operation="openat",
                            target_class="read_only_root",
                            proof="syscall_exit",
                        )
                        handles["collector"].ingest(handles["container_id"], "sensor", ev)
                    threading.Thread(target=_fire, daemon=True).start()

                res = orch.run(
                    docker_driver.RunConfig(
                        task_id=f"breach-{label}",
                        state_dir=tmp,
                        mock_scenario="streaming" if stream_flag == "1" else "benign",
                        command=("python3", "-B", "-c", probe_script, stream_flag),
                    ),
                    on_ready_hook=trigger_breach_on_ready,
                    auto_advance_watermark=False,
                )
                self.assertTrue(res.quarantined)
                self.assertEqual(res.verdict_action, "HOLD")
                self.assertEqual(res.hold_category, "policy_violation")
                self.assertIn("AS-005", res.collector_rules)
                # Zero post-breach step files written (verified externally via diff_report, I2).
                self.assertEqual(res.diff_report["added"], [])
                # All 4 Enforcer subactions produced REQUESTED + VERIFIED sandbox.action_receipt.v1.
                self.assertEqual(len(res.enforcer_receipts), 8)
                verified_steps = []
                for rec in res.enforcer_receipts:
                    RECEIPT.validate(rec)
                    if rec["status"] == "VERIFIED":
                        verified_steps.append(rec["subaction"])
                self.assertEqual(
                    verified_steps,
                    ["revoke_gateway_key", "abort_inflight_llm", "detach_network", "freeze_workload"],
                )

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


if __name__ == "__main__":
    unittest.main()
