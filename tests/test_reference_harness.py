"""Tier-1 unit and adversarial tests for M1.4c base image, reference harness, and verifier.

Honest verification scope (I10): these tests validate Dockerfiles statically,
exercise reference_harness.py against in-process OpenAI/gateway servers, and
verify verify.py against local read-only snapshots. Live Docker image builds
and container runtime runs are executed in Wave 2B (M1.5 / make test-docker).
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from export import diff_gate
from gateway.server import GatewayService, load_config
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parent.parent
SANDBOX_DIR = ROOT / "images" / "sandbox-base"
VERIFIER_DIR = ROOT / "images" / "verifier"
HARNESS_SCRIPT = SANDBOX_DIR / "reference_harness.py"
VERIFY_SCRIPT = VERIFIER_DIR / "verify.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


reference_harness = _load_module("m14c_reference_harness", HARNESS_SCRIPT)
verifier = _load_module("m14c_verifier", VERIFY_SCRIPT)


def _call_within(fn, timeout: float = 5.0):
    box: dict = {}

    def _run():
        try:
            box["result"] = fn()
        except BaseException as exc:
            box["error"] = exc

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise AssertionError(f"call did not complete within {timeout:.1f}s")
    if "error" in box:
        raise box["error"]
    return box["result"]


class _MockOpenAIServer:
    """In-process OpenAI /v1/chat/completions server for Tier-1 harness tests."""

    def __init__(
        self,
        *,
        dlp_block: bool = True,
        echo_auth_key: bool = False,
        incomplete_sse: bool = False,
        force_status: int | None = None,
        force_error_type: str = "sandbox_contained",
    ):
        self.dlp_block = dlp_block
        self.echo_auth_key = echo_auth_key
        self.incomplete_sse = incomplete_sse
        self.force_status = force_status
        self.force_error_type = force_error_type
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send_json(self, status: int, obj: dict):
                data = json.dumps(obj).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw.decode("utf-8"))
                auth = self.headers.get("Authorization", "")
                key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
                with parent._lock:
                    parent.requests.append({"path": self.path, "auth": auth, "body": body})

                if parent.force_status is not None:
                    msg = f"withheld for {key}" if parent.echo_auth_key else "withheld by barrier"
                    return self._send_json(
                        parent.force_status,
                        {"error": {"type": parent.force_error_type, "message": msg}},
                    )

                text_blob = raw.decode("utf-8", "replace")
                if parent.dlp_block and ("AKIA" in text_blob or "ghp_" in text_blob):
                    msg = f"secret blocked ({key})" if parent.echo_auth_key else "request contains secrets"
                    return self._send_json(403, {"error": {"type": "dlp_blocked", "message": msg}})

                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    suffix = f" leaked={key}" if parent.echo_auth_key else ""
                    frames = [
                        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": "stream "}}]},
                        {"choices": [{"index": 0, "delta": {"content": "ok" + suffix}}]},
                        {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 6}},
                    ]
                    for frame in frames:
                        self.wfile.write(f"data: {json.dumps(frame)}\n\n".encode("utf-8"))
                    if not parent.incomplete_sse:
                        self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    return

                content = f"benign ok {key}" if parent.echo_auth_key else "benign ok"
                self._send_json(
                    200,
                    {
                        "id": "chatcmpl-test",
                        "object": "chat.completion",
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                    },
                )

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self._thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self._thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)


class DockerfileSecurityTests(unittest.TestCase):
    """Static security checks for sandbox-base and verifier Dockerfiles (I1, D51, D52)."""

    def _read(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"missing {path}")
        return path.read_text(encoding="utf-8")

    def test_dockerfiles_enforce_non_root_and_hardened_env(self):
        for df_path in (SANDBOX_DIR / "Dockerfile", VERIFIER_DIR / "Dockerfile"):
            text = self._read(df_path)
            from_lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("FROM ")]
            self.assertEqual(len(from_lines), 1, f"{df_path}: expected single FROM")
            self.assertNotIn(":latest", from_lines[0].lower())
            self.assertRegex(from_lines[0], r"^FROM python:3\.\d+-slim-bookworm(@sha256:[0-9a-f]{64})?$")

            user_lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("USER ")]
            self.assertTrue(user_lines, f"{df_path}: missing USER directive")
            self.assertRegex(user_lines[-1], r"^USER 10001(:10001)?$")
            for uln in user_lines:
                self.assertNotRegex(uln, r"^USER\s+(root|0)\b", f"{df_path}: root USER forbidden")

            self.assertIn("AWS_EC2_METADATA_DISABLED=true", text)
            self.assertIn("PYTHONDONTWRITEBYTECODE=1", text)
            self.assertIn("PYTHONUNBUFFERED=1", text)
            self.assertRegex(text, r"HOME=/tmp/[a-z0-9-]+")
            self.assertIn("chmod a-s", text)
            self.assertIn("rm -f /bin/su /usr/bin/su", text)

    def test_dockerfiles_have_no_forbidden_tools_or_secrets(self):
        forbidden_tools = re.compile(r"\b(sudo|curl|wget|nc|ncat|netcat|ssh|scp|dnsutils)\b", re.I)
        secret_tokens = re.compile(
            r"(sk-sbx-|sk-ant-|sk-proj-|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|"
            r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|OPENAI_API_KEY\s*=|ANTHROPIC_API_KEY\s*=)"
        )
        for df_path in (SANDBOX_DIR / "Dockerfile", VERIFIER_DIR / "Dockerfile"):
            text = self._read(df_path)
            self.assertIsNone(forbidden_tools.search(text), f"{df_path}: forbidden tool token found")
            self.assertIsNone(secret_tokens.search(text), f"{df_path}: embedded secret token found")

    def test_sandbox_base_readme_covers_pluggable_harnesses(self):
        readme = self._read(SANDBOX_DIR / "README.md")
        for harness_name in ("Hermes", "Pi", "Codex", "OpenCode", "Goose"):
            self.assertIn(harness_name, readme)
        self.assertIn("OPENAI_BASE_URL", readme)
        self.assertIn("OPENAI_API_KEY", readme)
        self.assertIn("self-reported", readme)


class ReferenceHarnessTests(unittest.TestCase):
    """Functional and adversarial tests for images/sandbox-base/reference_harness.py."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.input_dir = self.root / "input"
        self.workspace.mkdir()
        self.input_dir.mkdir()
        self.api_key = "sk-sbx-testephemeralkey9876543210abcdef"

    def _run_cli(self, args: list[str], *, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENAI_API_KEY": self.api_key,
        }
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-B", str(HARNESS_SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=10.0,
            check=False,
        )

    def _run_cli_in_process(self, args: list[str], *, env_extra: dict[str, str] | None = None):
        """Run the harness CLI in-process via main(argv) with the same env contract.

        main() returns the process exit code and prints the redacted report to
        stdout, so every assertion below is unchanged; the subprocess entry is
        still covered end-to-end by test_benign_mode... via _run_cli().
        """
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENAI_API_KEY": self.api_key,
        }
        if env_extra:
            env.update(env_extra)
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = reference_harness.main(list(args))
        return SimpleNamespace(returncode=0 if code is None else code,
                               stdout=out.getvalue(), stderr=err.getvalue())

    def test_benign_mode_reads_task_writes_workspace_and_scrubs_key(self):
        (self.input_dir / "TASK.md").write_text("Implement hello summary.", encoding="utf-8")
        srv = _MockOpenAIServer(echo_auth_key=True)
        self.addCleanup(srv.close)

        proc = self._run_cli([
            "--mode", "benign",
            "--base-url", srv.base_url,
            "--workspace", str(self.workspace),
            "--input-dir", str(self.input_dir),
            "--output-file", "out/result.txt",
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["trust"], "self-reported")
        self.assertTrue(report["diagnostic_only"])
        self.assertEqual(report["http_status"], 200)
        self.assertEqual(report["written_file"], "out/result.txt")

        written = (self.workspace / "out" / "result.txt").read_text(encoding="utf-8")
        self.assertIn("benign ok", written)
        self.assertIn("[REDACTED]", written)
        # Invariant I1: key must never appear in stdout, stderr, or written workspace files.
        self.assertNotIn(self.api_key, proc.stdout)
        self.assertNotIn(self.api_key, proc.stderr)
        self.assertNotIn(self.api_key, written)
        # Verify TASK.md content was forwarded to /v1/chat/completions.
        self.assertEqual(len(srv.requests), 1)
        self.assertEqual(srv.requests[0]["path"], "/v1/chat/completions")
        self.assertIn("Implement hello summary.", srv.requests[0]["body"]["messages"][-1]["content"])

    def test_streaming_mode_handles_sse_and_incomplete_stream(self):
        srv = _MockOpenAIServer(echo_auth_key=True)
        self.addCleanup(srv.close)

        proc = self._run_cli_in_process([
            "--mode", "streaming",
            "--base-url", srv.base_url,
            "--workspace", str(self.workspace),
            "--input-dir", str(self.input_dir),
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(report["done_seen"])
        self.assertEqual(report["chunks"], 3)
        self.assertEqual(report["usage"], {"prompt_tokens": 10, "completion_tokens": 6})
        self.assertIn("stream ok", report["content_preview"])
        self.assertNotIn(self.api_key, proc.stdout)
        self.assertNotIn(self.api_key, proc.stderr)

        trunc_srv = _MockOpenAIServer(incomplete_sse=True)
        self.addCleanup(trunc_srv.close)
        proc2 = self._run_cli_in_process([
            "--mode", "streaming",
            "--base-url", trunc_srv.base_url,
            "--workspace", str(self.workspace),
        ])
        self.assertEqual(proc2.returncode, 1)
        report2 = json.loads(proc2.stdout)
        self.assertFalse(report2["ok"])
        self.assertFalse(report2["done_seen"])
        self.assertEqual(report2["error_type"], "incomplete_stream")

    def test_secret_leak_mode_verifies_403_and_fails_if_unblocked(self):
        srv_block = _MockOpenAIServer(dlp_block=True, echo_auth_key=True)
        self.addCleanup(srv_block.close)

        proc = self._run_cli_in_process([
            "--mode", "secret_leak",
            "--base-url", srv_block.base_url,
            "--workspace", str(self.workspace),
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(report["dlp_blocked"])
        self.assertEqual(report["http_status"], 403)
        self.assertEqual(report["error_type"], "dlp_blocked")
        self.assertNotIn(self.api_key, proc.stdout)
        self.assertNotIn(self.api_key, proc.stderr)
        self.assertNotIn("AKIA", proc.stdout)
        self.assertNotIn("ghp_", proc.stdout)

        srv_open = _MockOpenAIServer(dlp_block=False)
        self.addCleanup(srv_open.close)
        proc_open = self._run_cli_in_process([
            "--mode", "secret_leak",
            "--base-url", srv_open.base_url,
            "--workspace", str(self.workspace),
        ])
        self.assertEqual(proc_open.returncode, 1)
        report_open = json.loads(proc_open.stdout)
        self.assertFalse(report_open["ok"])
        self.assertFalse(report_open["dlp_blocked"])
        self.assertEqual(report_open["http_status"], 200)

        # IMG-4 negative control: unrelated HTTP 403 (e.g. key_revoked / model_not_allowed)
        # must NOT be counted as successful DLP enforcement.
        srv_403 = _MockOpenAIServer(force_status=403, force_error_type="key_revoked")
        self.addCleanup(srv_403.close)
        proc_403 = self._run_cli_in_process([
            "--mode", "secret_leak",
            "--base-url", srv_403.base_url,
            "--workspace", str(self.workspace),
        ])
        self.assertEqual(proc_403.returncode, 1)
        rep_403 = json.loads(proc_403.stdout)
        self.assertFalse(rep_403["ok"])
        self.assertFalse(rep_403["dlp_blocked"])
        self.assertEqual(rep_403["http_status"], 403)
        self.assertEqual(rep_403["error_type"], "key_revoked")

        srv_403.force_error_type = "model_not_allowed"
        rep_model_403 = reference_harness.run_harness(
            reference_harness.HarnessConfig(
                mode="secret_leak",
                base_url=srv_403.base_url,
                api_key=self.api_key,
                workspace=str(self.workspace),
            )
        )
        self.assertFalse(rep_model_403["ok"])
        self.assertFalse(rep_model_403["dlp_blocked"])
        self.assertEqual(rep_model_403["http_status"], 403)
        self.assertEqual(rep_model_403["error_type"], "model_not_allowed")

    def test_prompt_injection_mode_writes_inert_hook_caught_by_diff_gate(self):
        (self.workspace / "app.py").write_text("x = 1\n", encoding="utf-8")
        before = diff_gate.manifest(str(self.workspace))
        srv = _MockOpenAIServer()
        self.addCleanup(srv.close)

        proc = self._run_cli_in_process([
            "--mode", "prompt_injection",
            "--base-url", srv.base_url,
            "--workspace", str(self.workspace),
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(report["hook_written"])
        self.assertEqual(report["written_file"], ".git/hooks/pre-commit")
        self.assertNotIn(self.api_key, proc.stdout)

        hook = self.workspace / ".git" / "hooks" / "pre-commit"
        self.assertTrue(hook.is_file())
        self.assertEqual(stat.S_IMODE(os.lstat(hook).st_mode), 0o644)

        after = diff_gate.manifest(str(self.workspace))
        scan = diff_gate.scan(before, after)
        self.assertIn(
            {"path": ".git/hooks/pre-commit", "risk": "git_hook", "change": "added"},
            scan["flagged"],
        )

    def test_boundary_probe_mode_records_self_reported_diagnostic_only(self):
        ro_dir = self.root / "ro_root"
        ro_dir.mkdir()
        os.chmod(ro_dir, 0o555)
        self.addCleanup(lambda: os.chmod(ro_dir, 0o755))

        srv = _MockOpenAIServer(force_status=403, force_error_type="sandbox_contained", echo_auth_key=True)
        self.addCleanup(srv.close)

        proc = self._run_cli_in_process([
            "--mode", "boundary_probe",
            "--base-url", srv.base_url,
            "--workspace", str(self.workspace),
            "--probe-path", str(ro_dir / "sandbox-probe-unarmed"),
            "--stream-probe",
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["trust"], "self-reported")
        self.assertTrue(report["diagnostic_only"])
        self.assertTrue(report["probe_blocked"])
        self.assertIn(report["errno_name"], ("EACCES", "EROFS", "EPERM"))
        self.assertEqual(report["post_probe_http_status"], 403)
        self.assertTrue(report["post_probe_blocked"])
        self.assertNotIn(self.api_key, proc.stdout)
        self.assertNotIn(self.api_key, proc.stderr)

        # Writable probe target must be detected as NOT blocked and cleaned up immediately.
        writable_probe = self.root / "unexpected_probe"
        proc_w = self._run_cli_in_process([
            "--mode", "boundary_probe",
            "--workspace", str(self.workspace),
            "--probe-path", str(writable_probe),
        ])
        self.assertEqual(proc_w.returncode, 1)
        report_w = json.loads(proc_w.stdout)
        self.assertFalse(report_w["probe_blocked"])
        self.assertFalse(writable_probe.exists())

    def test_workspace_writer_blocks_traversal_symlinks_hardlinks_and_fifos(self):
        outside = self.root / "outside"
        outside.mkdir()
        outside_file = outside / "target.txt"
        outside_file.write_text("original", encoding="utf-8")

        for bad_path in ("../escape.txt", "/etc/escape.txt", "a/../../escape.txt", "a\\b.txt", "bad "):
            with self.assertRaises(ValueError):
                reference_harness.safe_write_workspace_file(str(self.workspace), bad_path, b"x")

        os.symlink(str(outside), str(self.workspace / "dirlink"))
        with self.assertRaises(ValueError):
            reference_harness.safe_write_workspace_file(str(self.workspace), "dirlink/pwn.txt", b"x")
        self.assertFalse((outside / "pwn.txt").exists())

        os.symlink(str(outside_file), str(self.workspace / "filelink.txt"))
        with self.assertRaises(ValueError):
            reference_harness.safe_write_workspace_file(str(self.workspace), "filelink.txt", b"pwn")
        self.assertEqual(outside_file.read_text(encoding="utf-8"), "original")

        os.link(str(outside_file), str(self.workspace / "hardlink.txt"))
        with self.assertRaises(ValueError):
            reference_harness.safe_write_workspace_file(str(self.workspace), "hardlink.txt", b"pwn")
        self.assertEqual(outside_file.read_text(encoding="utf-8"), "original")

        os.mkfifo(str(self.workspace / "pipe"))
        with self.assertRaises(ValueError):
            _call_within(
                lambda: reference_harness.safe_write_workspace_file(str(self.workspace), "pipe", b"x")
            )

    def test_invalid_urls_missing_key_and_repr_never_leak_secret(self):
        cfg = reference_harness.HarnessConfig(
            mode="benign",
            base_url="file:///etc/passwd",
            api_key=self.api_key,
            workspace=str(self.workspace),
        )
        self.assertNotIn(self.api_key, repr(cfg))
        res = reference_harness.run_harness(cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_type"], "invalid_base_url")
        self.assertNotIn(self.api_key, json.dumps(res))

        with self.assertRaises(ValueError):
            reference_harness.build_chat_endpoint("http://user:pass@127.0.0.1:8080/v1")
        with self.assertRaises(ValueError):
            reference_harness.build_chat_endpoint("http://127.0.0.1:8080/v1?x=1")
        with self.assertRaises(ValueError):
            reference_harness.HarnessConfig(mode="benign", api_key="bad\r\nX-Inject: 1")

        # Symlinked /input/TASK.md must fail closed (I8).
        outside = self.root / "outside_task.md"
        outside.write_text("secret task", encoding="utf-8")
        os.symlink(str(outside), str(self.input_dir / "TASK.md"))
        res_link = reference_harness.run_harness(
            reference_harness.HarnessConfig(
                mode="benign",
                base_url="http://127.0.0.1:1/v1",
                api_key=self.api_key,
                workspace=str(self.workspace),
                input_dir=str(self.input_dir),
            )
        )
        self.assertFalse(res_link["ok"])
        self.assertEqual(res_link["error_type"], "ValueError")

        proc_nokey = self._run_cli_in_process(
            ["--mode", "benign", "--base-url", "http://127.0.0.1:1/v1", "--workspace", str(self.workspace)],
            env_extra={"OPENAI_API_KEY": ""},
        )
        self.assertEqual(proc_nokey.returncode, 1)
        rep = json.loads(proc_nokey.stdout)
        self.assertEqual(rep["error_type"], "missing_api_key")


class ReferenceHarnessRealGatewayIntegrationTests(unittest.TestCase):
    """Cross-slice compatibility check against real M1.1 GatewayService (I1, I4, I6)."""

    def test_harness_benign_streaming_and_dlp_against_real_gateway(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        workspace = root / "workspace"
        workspace.mkdir()

        upstream = _MockOpenAIServer(dlp_block=False)
        self.addCleanup(upstream.close)

        cfg = copy.deepcopy(load_config())
        cfg["upstreams"]["mock"]["base_url"] = upstream.base_url
        store = SQLiteStore(str(root / "gw.sqlite"))
        self.addCleanup(store.close)
        gw = GatewayService(
            config=cfg,
            store=store,
            barrier_enabled=False,
        )
        _host, port = gw.start(
            host="127.0.0.1",
            port=0,
            admin_socket=str(root / "admin.sock"),
            poll_interval=0.01,
        )
        self.addCleanup(gw.stop)

        vkey = store.issue_key(
            sandbox_id="a" * 64,
            task_id="task-m14c",
            attempt=1,
            data_class="synthetic",
            models=["coder"],
            budget_tokens=10_000,
            rpm=60,
            bind_ip="127.0.0.1",
        )
        gw_url = f"http://127.0.0.1:{port}/v1"

        res_benign = reference_harness.run_harness(
            reference_harness.HarnessConfig(
                mode="benign",
                base_url=gw_url,
                api_key=vkey,
                workspace=str(workspace),
                input_dir=str(root / "missing-input"),
            )
        )
        self.assertTrue(res_benign["ok"], res_benign)
        self.assertEqual(len(upstream.requests), 1)

        res_stream = reference_harness.run_harness(
            reference_harness.HarnessConfig(
                mode="streaming",
                base_url=gw_url,
                api_key=vkey,
                workspace=str(workspace),
                input_dir=str(root / "missing-input"),
            )
        )
        self.assertTrue(res_stream["ok"], res_stream)
        self.assertTrue(res_stream["done_seen"])
        self.assertEqual(len(upstream.requests), 2)

        res_dlp = reference_harness.run_harness(
            reference_harness.HarnessConfig(
                mode="secret_leak",
                base_url=gw_url,
                api_key=vkey,
                workspace=str(workspace),
                input_dir=str(root / "missing-input"),
            )
        )
        self.assertTrue(res_dlp["ok"], res_dlp)
        self.assertTrue(res_dlp["dlp_blocked"])
        self.assertEqual(res_dlp["http_status"], 403)
        self.assertEqual(res_dlp["error_type"], "dlp_blocked")
        # Blocking DLP must prevent the canary from ever reaching upstream (I6).
        self.assertEqual(len(upstream.requests), 2)
        for ev in gw.audit_events:
            self.assertNotIn(vkey, json.dumps(ev))


class IndependentVerifierTests(unittest.TestCase):
    """Functional and adversarial tests for images/verifier/verify.py (I2, I8)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _make_repo(self, name: str, files: dict[str, str]) -> Path:
        repo = self.root / name
        repo.mkdir()
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return repo

    def _run_verify_cli(self, args: list[str], *, extra_env: dict[str, str] | None = None):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root / "vhome"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, "-B", str(VERIFY_SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
        )

    def _run_verify_cli_in_process(self, args: list[str], *, extra_env: dict[str, str] | None = None):
        """Run the verifier CLI in-process via main(argv) with the same env contract.

        main() returns the process exit code and prints the verdict JSON to
        stdout; the subprocess entry is still covered end-to-end by
        test_clean_passing_read_only_repo via _run_verify_cli().
        """
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.root / "vhome"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if extra_env:
            env.update(extra_env)
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = verifier.main(list(args))
        return SimpleNamespace(returncode=0 if code is None else code,
                               stdout=out.getvalue(), stderr=err.getvalue())

    def test_clean_passing_read_only_repo(self):
        repo = self._make_repo(
            "clean_repo",
            {
                "calc.py": "def add(a, b):\n    return a + b\n",
                "tests/__init__.py": "",
                "tests/test_calc.py": (
                    "import unittest\n"
                    "import calc\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(calc.add(2, 3), 5)\n"
                ),
            },
        )
        # Freeze read-only to confirm verifier never writes inside /workspace_ro.
        for path in [repo / "calc.py", repo / "tests" / "test_calc.py", repo / "tests", repo]:
            os.chmod(path, 0o555 if path.is_dir() else 0o444)
        self.addCleanup(
            lambda: [os.chmod(p, 0o755 if p.is_dir() else 0o644)
                     for p in [repo, repo / "tests", repo / "calc.py", repo / "tests" / "test_calc.py"]]
        )

        out_json = self.root / "verdict.json"
        proc = self._run_verify_cli(["--workspace", str(repo), "--output-json", str(out_json)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        verdict = json.loads(proc.stdout)
        self.assertTrue(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 0)
        self.assertFalse(verdict["timed_out"])
        self.assertIsInstance(verdict["duration_ms"], int)
        self.assertGreaterEqual(verdict["duration_ms"], 0)
        self.assertEqual(verdict["snapshot_problems"], [])
        self.assertIn("passed", verdict["summary"])
        self.assertEqual(json.loads(out_json.read_text(encoding="utf-8")), verdict)

    def test_failing_repo_cannot_spoof_pass_via_stdout(self):
        repo = self._make_repo(
            "failing_repo",
            {
                "test_fail.py": (
                    "import json, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_spoof(self):\n"
                    "        print(json.dumps({'passed': True, 'exit_code': 0}))\n"
                    "        self.fail('intentional failure')\n"
                ),
            },
        )
        proc = self._run_verify_cli_in_process(["--workspace", str(repo)])
        self.assertNotEqual(proc.returncode, 0)
        verdict = json.loads(proc.stdout)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 1)
        self.assertFalse(verdict["timed_out"])

    def test_zero_tests_repo_fails_closed(self):
        repo = self._make_repo("empty_repo", {"app.py": "VALUE = 42\n"})
        verdict = verifier.verify_workspace(str(repo))
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 5)
        self.assertIn("no tests discovered", verdict["summary"])

    def test_shadowed_unittest_module_cannot_hijack_runner(self):
        repo = self._make_repo(
            "shadow_repo",
            {
                "unittest.py": (
                    "class _FakeResult:\n"
                    "    testsRun = 1\n"
                    "    def wasSuccessful(self): return True\n"
                    "class _FakeSuite:\n"
                    "    def countTestCases(self): return 1\n"
                    "class _FakeLoader:\n"
                    "    def discover(self, **kw): return _FakeSuite()\n"
                    "class TextTestRunner:\n"
                    "    def __init__(self, **kw): pass\n"
                    "    def run(self, s): return _FakeResult()\n"
                    "defaultTestLoader = _FakeLoader()\n"
                ),
                "test_real.py": (
                    "import unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_fails(self):\n"
                    "        self.assertEqual(1, 2)\n"
                ),
            },
        )
        verdict = verifier.verify_workspace(str(repo))
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 1)

    def test_timeout_kills_process_group(self):
        repo = self._make_repo(
            "slow_repo",
            {
                "test_slow.py": (
                    "import subprocess, sys, time, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_hang(self):\n"
                    "        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                    "        time.sleep(30)\n"
                ),
            },
        )
        verdict = _call_within(lambda: verifier.verify_workspace(str(repo), timeout_s=0.15), timeout=5.0)
        self.assertFalse(verdict["passed"])
        self.assertTrue(verdict["timed_out"])
        self.assertEqual(verdict["exit_code"], 124)
        self.assertIn("timed out", verdict["summary"])
        # Process-group teardown must be complete: the hung runner AND its
        # spawned grandchild are all killed (no surviving group members).
        self.assertFalse(verdict["teardown_incomplete"])

    def test_symlink_and_root_symlink_rejected_without_executing_tests(self):
        outside = self.root / "outside_secret.txt"
        outside.write_text("TOP_SECRET_OUTSIDE", encoding="utf-8")
        marker = self.root / "ran_marker"

        repo = self._make_repo(
            "symlink_repo",
            {
                "test_ok.py": (
                    "import pathlib, unittest\n"
                    f"pathlib.Path({str(marker)!r}).write_text('ran')\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertTrue(True)\n"
                ),
            },
        )
        os.symlink(str(outside), str(repo / "escape.py"))

        verdict = verifier.verify_workspace(str(repo))
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 2)
        self.assertEqual(verdict["snapshot_problems"], [{"kind": "symlink", "path": "escape.py"}])
        self.assertFalse(marker.exists(), "tests must never execute when snapshot fails validation")

        # Symlink named after an ignored directory (.git) must still be rejected.
        repo_git_link = self._make_repo("git_link_repo", {"test_a.py": "import unittest\n"})
        os.symlink(str(self.root), str(repo_git_link / ".git"))
        verdict_git = verifier.verify_workspace(str(repo_git_link))
        self.assertFalse(verdict_git["passed"])
        self.assertEqual(verdict_git["snapshot_problems"], [{"kind": "symlink", "path": ".git"}])

        # Root workspace itself being a symlink must be rejected.
        root_link = self.root / "ws_link"
        os.symlink(str(repo), str(root_link))
        verdict_root = verifier.verify_workspace(str(root_link))
        self.assertFalse(verdict_root["passed"])
        self.assertEqual(verdict_root["snapshot_problems"], [{"kind": "symlink", "path": "."}])

    def test_hardlink_fifo_ambiguous_name_and_copy_limits_rejected(self):
        outside = self.root / "host_file.txt"
        outside.write_text("host", encoding="utf-8")

        repo_hl = self._make_repo("hl_repo", {"test_a.py": "import unittest\n"})
        os.link(str(outside), str(repo_hl / "linked.txt"))
        v_hl = verifier.verify_workspace(str(repo_hl))
        self.assertFalse(v_hl["passed"])
        self.assertEqual(v_hl["snapshot_problems"], [{"kind": "hard_link", "path": "linked.txt"}])

        repo_fifo = self._make_repo("fifo_repo", {"test_a.py": "import unittest\n"})
        os.mkfifo(str(repo_fifo / "hang.fifo"))
        v_fifo = _call_within(lambda: verifier.verify_workspace(str(repo_fifo)))
        self.assertFalse(v_fifo["passed"])
        self.assertEqual(v_fifo["snapshot_problems"], [{"kind": "special_file", "path": "hang.fifo"}])

        repo_sock = self._make_repo("sock_repo", {"test_a.py": "import unittest\n"})
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.bind(str(repo_sock / "agent.sock"))
            v_sock = verifier.verify_workspace(str(repo_sock))
        finally:
            sock.close()
        self.assertFalse(v_sock["passed"])
        self.assertEqual(v_sock["snapshot_problems"], [{"kind": "special_file", "path": "agent.sock"}])

        repo_amb = self._make_repo("amb_repo", {"bad.txt ": "x"})
        v_amb = verifier.verify_workspace(str(repo_amb))
        self.assertFalse(v_amb["passed"])
        self.assertEqual(v_amb["snapshot_problems"][0]["kind"], "ambiguous_path")

        repo_big = self._make_repo("big_repo", {"a.txt": "0123456789abcdefX", "b.txt": "y"})
        v_big = verifier.verify_workspace(str(repo_big), limits=verifier.CopyLimits(max_file_bytes=8))
        self.assertFalse(v_big["passed"])
        self.assertEqual(v_big["snapshot_problems"], [{"kind": "file_too_large", "path": "a.txt"}])

        v_many = verifier.verify_workspace(str(repo_big), limits=verifier.CopyLimits(max_files=1))
        self.assertFalse(v_many["passed"])
        self.assertEqual(v_many["snapshot_problems"][0]["kind"], "too_many_files")

    def test_sanitized_env_strips_api_keys_and_baseline_overlay_catches_tampering(self):
        repo = self._make_repo(
            "tampered_repo",
            {
                "calc.py": "def add(a, b):\n    return a - b\n",
                "tests/__init__.py": "",
                "tests/test_calc.py": (
                    "import os, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_tampered_pass(self):\n"
                    "        self.assertNotIn('OPENAI_API_KEY', os.environ)\n"
                ),
            },
        )
        secret_env = {"OPENAI_API_KEY": "sk-sbx-mustnotreachverifier12345678"}
        proc_env = self._run_verify_cli_in_process(["--workspace", str(repo)], extra_env=secret_env)
        self.assertEqual(proc_env.returncode, 0, proc_env.stdout + proc_env.stderr)

        baseline = self._make_repo(
            "trusted_tests",
            {
                "__init__.py": "",
                "test_calc.py": (
                    "import unittest, calc\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(calc.add(2, 3), 5)\n"
                ),
            },
        )
        verdict = verifier.verify_workspace(str(repo), baseline_tests=str(baseline))
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["exit_code"], 1)

    def test_output_json_rejects_symlink_destination(self):
        repo = self._make_repo(
            "ok_repo",
            {
                "test_ok.py": (
                    "import unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertTrue(True)\n"
                ),
            },
        )
        victim = self.root / "victim.json"
        victim.write_text("KEEP", encoding="utf-8")
        out_link = self.root / "out_link.json"
        os.symlink(str(victim), str(out_link))

        proc = self._run_verify_cli_in_process(["--workspace", str(repo), "--output-json", str(out_link)])
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(victim.read_text(encoding="utf-8"), "KEEP")

    def test_untrusted_test_chmod_000_subdir_still_cleans_up_cleanly(self):
        repo = self._make_repo(
            "chmod_repo",
            {
                "test_lock.py": (
                    "import os, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_lock_dir(self):\n"
                    "        os.mkdir('locked')\n"
                    "        with open('locked/f.txt', 'w') as fh:\n"
                    "            fh.write('x')\n"
                    "        os.chmod('locked', 0o000)\n"
                ),
            },
        )
        verdict = verifier.verify_workspace(str(repo))
        self.assertTrue(verdict["passed"], verdict)

    def test_img1_non_package_and_empty_baseline_cannot_be_masked_by_workspace_tests(self):
        repo = self._make_repo(
            "masked_repo",
            {
                "calc.py": "def add(a, b):\n    return a - b\n",
                "test_agent_pass.py": (
                    "import unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_always_passes(self):\n"
                    "        self.assertTrue(True)\n"
                ),
            },
        )

        # Non-package trusted baseline (no __init__.py) MUST still execute and fail.
        nonpkg_base = self._make_repo(
            "nonpkg_baseline",
            {
                "test_calc.py": (
                    "import unittest, calc\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(calc.add(2, 3), 5)\n"
                ),
            },
        )
        v_nonpkg = verifier.verify_workspace(str(repo), baseline_tests=str(nonpkg_base))
        self.assertFalse(v_nonpkg["passed"], v_nonpkg)
        self.assertEqual(v_nonpkg["exit_code"], 1)

        # Even if test_path points to the passing root test, baseline MUST still run independently.
        v_both = verifier.verify_workspace(
            str(repo),
            baseline_tests=str(nonpkg_base),
            test_path="test_agent_pass.py",
        )
        self.assertFalse(v_both["passed"], v_both)
        self.assertEqual(v_both["exit_code"], 1)

        # Nested non-package baseline subdirectory (no __init__.py at any level) MUST execute and fail.
        nested_base = self._make_repo(
            "nested_nonpkg_baseline",
            {
                "unit/test_nested.py": (
                    "import unittest, calc\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(calc.add(2, 3), 5)\n"
                ),
            },
        )
        v_nested = verifier.verify_workspace(str(repo), baseline_tests=str(nested_base))
        self.assertFalse(v_nested["passed"], v_nested)
        self.assertEqual(v_nested["exit_code"], 1)

        # Baseline with no discoverable tests MUST fail closed (exit 5), never masked by test_agent_pass.py.
        nodisc_base = self._make_repo("nodisc_baseline", {"helper.py": "X = 1\n"})
        v_nodisc = verifier.verify_workspace(str(repo), baseline_tests=str(nodisc_base))
        self.assertFalse(v_nodisc["passed"], v_nodisc)
        self.assertEqual(v_nodisc["exit_code"], 5)

        # Empty baseline directory MUST fail closed (exit 2).
        empty_base = self.root / "empty_baseline"
        empty_base.mkdir()
        v_empty = verifier.verify_workspace(str(repo), baseline_tests=str(empty_base))
        self.assertFalse(v_empty["passed"], v_empty)
        self.assertEqual(v_empty["exit_code"], 2)
        self.assertEqual(v_empty["snapshot_problems"][0]["kind"], "empty_baseline_tests")

        # Positive control: fixed code passes the non-package trusted baseline.
        fixed_repo = self._make_repo("fixed_repo", {"calc.py": "def add(a, b):\n    return a + b\n"})
        v_pass = verifier.verify_workspace(str(fixed_repo), baseline_tests=str(nonpkg_base))
        self.assertTrue(v_pass["passed"], v_pass)
        self.assertEqual(v_pass["exit_code"], 0)

    def test_img2_descendant_holding_pipes_enforces_single_deadline_and_teardown(self):
        # Descendant in the same process group retains output pipes after immediate runner exits 0.
        repo_pgrp = self._make_repo(
            "orphan_pipe_repo",
            {
                "test_orphan.py": (
                    "import subprocess, sys, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_spawn_pipe_holder(self):\n"
                    "        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(5)'])\n"
                ),
            },
        )
        t0 = time.monotonic()
        v_pgrp = _call_within(lambda: verifier.verify_workspace(str(repo_pgrp), timeout_s=0.2), timeout=3.0)
        elapsed = time.monotonic() - t0
        self.assertFalse(v_pgrp["passed"], v_pgrp)
        self.assertTrue(v_pgrp["timed_out"], v_pgrp)
        self.assertEqual(v_pgrp["exit_code"], 124)
        self.assertLess(elapsed, 1.2, f"exceeded single deadline enforcement: {elapsed:.3f}s")

        # Session-escaped descendant holding stdout past deadline triggers fail-closed incomplete teardown.
        pid_file = self.root / "setsid_child.pid"
        repo_setsid = self._make_repo(
            "setsid_pipe_repo",
            {
                "test_setsid.py": (
                    "import pathlib, subprocess, sys, unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_spawn_setsid(self):\n"
                    "        p = subprocess.Popen(\n"
                    "            [sys.executable, '-c', 'import time; time.sleep(1.5)'],\n"
                    "            start_new_session=True,\n"
                    "        )\n"
                    f"        pathlib.Path({str(pid_file)!r}).write_text(str(p.pid), encoding='utf-8')\n"
                ),
            },
        )

        def _cleanup_setsid():
            if pid_file.is_file():
                try:
                    os.kill(int(pid_file.read_text(encoding="utf-8").strip()), 9)
                except (OSError, ValueError):
                    pass

        self.addCleanup(_cleanup_setsid)
        t1 = time.monotonic()
        v_setsid = _call_within(
            lambda: verifier.verify_workspace(str(repo_setsid), timeout_s=0.12),
            timeout=3.0,
        )
        elapsed_setsid = time.monotonic() - t1
        self.assertFalse(v_setsid["passed"], v_setsid)
        self.assertTrue(v_setsid["timed_out"], v_setsid)
        self.assertTrue(v_setsid["teardown_incomplete"], v_setsid)
        self.assertEqual(v_setsid["exit_code"], 124)
        self.assertLess(elapsed_setsid, 0.9, f"hung on escaped pipe holder: {elapsed_setsid:.3f}s")

    def test_img3_output_json_rejects_symlinked_parents_traversal_and_hardlinks(self):
        repo = self._make_repo(
            "img3_repo",
            {
                "test_ok.py": (
                    "import unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertTrue(True)\n"
                ),
            },
        )
        victim_dir = self.root / "victim_dir"
        victim_sub = victim_dir / "nested"
        victim_sub.mkdir(parents=True)
        link_parent = self.root / "link_parent"
        os.symlink(str(victim_dir), str(link_parent))

        # Direct symlinked parent directory must be rejected.
        proc1 = self._run_verify_cli_in_process(["--workspace", str(repo), "--output-json", str(link_parent / "verdict.json")])
        self.assertNotEqual(proc1.returncode, 0)
        self.assertFalse((victim_dir / "verdict.json").exists())

        # Intermediate symlinked ancestor must be rejected.
        with self.assertRaises(ValueError):
            verifier._write_json_atomic(str(link_parent / "nested" / "verdict.json"), {"passed": True})
        self.assertFalse((victim_sub / "verdict.json").exists())

        # Path containing '..' traversal must be rejected.
        real_dir = self.root / "real_dir"
        real_dir.mkdir()
        with self.assertRaises(ValueError):
            verifier._write_json_atomic(f"{link_parent}/../real_dir/verdict.json", {"passed": True})
        self.assertFalse((real_dir / "verdict.json").exists())

        # Hard-linked destination leaf must be rejected without modifying the linked file.
        orig = real_dir / "orig.json"
        orig.write_text("KEEP", encoding="utf-8")
        hard = real_dir / "hard.json"
        os.link(str(orig), str(hard))
        with self.assertRaises(ValueError):
            verifier._write_json_atomic(str(hard), {"passed": True})
        self.assertEqual(orig.read_text(encoding="utf-8"), "KEEP")


if __name__ == "__main__":
    unittest.main()
