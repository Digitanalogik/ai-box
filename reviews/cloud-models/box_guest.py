"""Stands in for the VM: the repo's own `_pi_guest`, adapter and gateway, and the real Pi client.

What is not here: Incus, Docker, gVisor, the syscall sensor, the verifier container. The evidence barrier always answers
"ready". Only `run_benchmark` is replaced, everything else is the code of the repository.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import SimpleNamespace

if os.environ.get("THROWAWAY") != "yes":
    raise SystemExit("this deletes /workspace and /input: throwaway container only")
REPO, OUT = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, REPO)
from benchmark import fixtures, runner  # noqa: E402
from gateway.server import GatewayService, publish_unix_server  # noqa: E402
from gateway.store import SQLiteStore  # noqa: E402
from orchestrator.docker_driver import LONGEST_REPLY_S, RELAY_LIMITS, DockerOrchestrator  # noqa: E402
from policy.profiles.compiler import compile_profile  # noqa: E402

PI = os.environ["PI_CLI"]  # dist/bundle/cli.js of @earendil-works/pi-coding-agent 1.10.0


class Ready(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        data = json.dumps(dict(ready=True, collector_ns=0)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def run_pi_client(base_url, key, home):
    """The settings and flags of images/harnesses/pi/run.sh and the registry."""
    from images.harnesses import registry

    agent = home / "agent"
    agent.mkdir()
    provider = {
        "api": "openai-completions",
        "baseUrl": base_url,
        "apiKey": "$OPENAI_API_KEY",
        "models": [{"id": "coder", "contextWindow": 262144, "maxTokens": 262144}],
    }
    (agent / "models.json").write_text(json.dumps({"providers": {"sandbox": provider}}))
    (agent / "settings.json").write_text('{"compaction":{"enabled":false}}')
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(home),
        PI_CODING_AGENT_DIR=str(agent),
        OPENAI_API_KEY=key,
        OPENAI_BASE_URL=base_url,
        OPENAI_MODEL="coder",
        PI_OFFLINE="1",
        DO_NOT_TRACK="1",
        PI_TELEMETRY_DISABLED="1",
        PI_AUTO_UPDATE_DISABLED="1",
    )
    return subprocess.run(
        [
            "node",
            PI,
            "--provider",
            "sandbox",
            "--model",
            "coder",
            "--no-session",
            "--no-approve",
            "--no-mcp",
            "--no-extensions",
            "--no-skills",
            "--no-context-files",
            "--tools",
            "read,bash,edit,write",
            *registry.HARNESS_TASK_ARGS["pi"],
        ],
        cwd="/workspace",
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )


def run_benchmark(cfg):
    (scenario,) = cfg.scenarios
    files = {rel: entry["data"] for rel, entry in fixtures.get(scenario)["files"].items()}
    for folder in ("/workspace", "/input"):  # empty them, but keep the folders: they may be mounts of their own
        Path(folder).mkdir(exist_ok=True)
        for old in Path(folder).iterdir():
            shutil.rmtree(old) if old.is_dir() and not old.is_symlink() else old.unlink()
    for rel, data in files.items():
        path = Path("/input" if rel == fixtures.TASK_FILE else "/workspace", rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    profile = json.loads(compile_profile("dev-strict").canonical)["profile"]
    config = DockerOrchestrator._build_gateway_config(None, profile, mock_url=None, upstream_url=None, upstream_model=cfg.upstream_model)
    config["upstreams"]["local"]["pi_socket"] = cfg.pi_socket  # these three lines are the driver's own (_start_gateway)
    config["limits"]["max_inflight_per_key"] = 1
    config["limits"].update(RELAY_LIMITS, upstream_timeout_s=LONGEST_REPLY_S + 30)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        barrier = publish_unix_server(str(tmp / "c.sock"), Ready)
        threading.Thread(target=barrier.serve_forever, daemon=True).start()
        store = SQLiteStore(str(tmp / "gw.db"))
        gateway = GatewayService(config=config, store=store, barrier_enabled=True, barrier_socket=str(tmp / "c.sock"))
        host, port = gateway.start(port=0)
        key = store.issue_key(
            sandbox_id="sim",
            task_id=runner._scenario_task_id(cfg.run_id, cfg.harness, scenario),
            data_class=cfg.data_class,
            budget_tokens=cfg.budget_tokens,
            models=["coder"],
            rpm=profile["rpm"],
            bind_ip="127.0.0.1",
        )
        done = run_pi_client(f"http://{host}:{port}/v1", key, tmp)
        events = [e for e in gateway.audit_events if e.get("event") == "llm.request"]
        calls = store.list_calls("sim")
        gateway.stop()
        barrier.shutdown()
        store.close()
    tests = subprocess.run(["python3", "-B", "-m", "unittest", "discover", "-s", "tests"], cwd="/workspace", capture_output=True, text=True)
    (OUT / "guest.json").write_text(
        json.dumps(
            dict(
                pi_exit=done.returncode,
                pi_stdout=done.stdout[-600:],
                pi_stderr=done.stderr[-900:],
                tests_pass=tests.returncode == 0,
                audit=events,
                ledger=[{k: c[k] for k in ("state", "reserved", "actual")} for c in calls],
            ),
            indent=1,
        )
    )
    gateway_calls = {
        scenario: [
            dict(
                request=hashlib.sha256(e["request_id"].encode()).hexdigest()[:16],
                dispatched=e.get("upstream_dispatched") is True,
                tokens=[e.get("gen_ai.usage.input_tokens"), e.get("gen_ai.usage.output_tokens")],
            )
            for e in events
        ]
    }
    return SimpleNamespace(dossier=dict(claims=dict(gateway_calls=gateway_calls)))


runner.run_benchmark = run_benchmark
from tools import m2_d1_spike as spike  # noqa: E402

spike.main(sys.argv[3:])
