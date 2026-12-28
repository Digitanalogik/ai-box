"""Real Claude Code 2.1.355 -> the repository's real gateway -> a small stand-in for the host relay -> a strict stand-in for Anthropic's API.

Two changes on the gateway's side: one more model name in its configuration and, with `free`, no fixed sampling. With `fixed` the gateway
adds temperature and top_p as it does today. The stand-in applies Anthropic's rule for them. The "vendor key" exists only in the relay stand-in.
  unshare -n python3 -B lo_up.py python3 -B claude_chain.py claude-bare|claude-normal fixed|free [cut|429]
"""

import http.client, json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from common import AIBOX, path as program  # noqa: E402

REPO = str(AIBOX)
sys.path.insert(0, REPO)
from benchmark import fixtures  # noqa: E402
from gateway.server import GatewayService, publish_unix_server  # noqa: E402
from gateway.store import SQLiteStore  # noqa: E402
from images.harnesses import registry  # noqa: E402
from orchestrator.docker_driver import LONGEST_REPLY_S, RELAY_LIMITS, DockerOrchestrator  # noqa: E402
from policy.profiles.compiler import compile_profile  # noqa: E402

MODE, SAMPLING, FAULT = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
MODEL, VENDOR_KEY = "claude-opus-5-6", "vendor-key-made-up-for-this-test"
CLAUDE = str(program("CLAUDE_BIN", "claude 2.1.355"))
FIX = (
    "python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
    "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\nprint('FIXED')\nPY"
)
PLAN = ["cat /input/TASK.md", FIX, "cd /workspace && python3 -B -m unittest discover -s tests 2>&1 | tail -n 3"]
SIGNATURES, vendor_log, faults = {}, [], {"left": 1 if FAULT == "429" else 0}


class Anthropic(BaseHTTPRequestHandler):
    """Strict where the documentation is: key header, version header, sampling, unchanged signatures, pings, cache counters.
    Sampling: platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration, read on 28 December 2026."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def fail(self, status, kind, message):
        data = json.dumps(dict(type="error", error=dict(type=kind, message=message), request_id="req_sim")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if status == 429:
            self.send_header("retry-after", "1")
        self.end_headers()
        self.wfile.write(data)
        vendor_log.append(f"{status} {kind}")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("x-api-key") != VENDOR_KEY:
            return self.fail(401, "authentication_error", "invalid x-api-key")
        if self.headers.get("anthropic-version") != "2023-06-01":
            return self.fail(400, "invalid_request_error", "anthropic-version: header is required")
        if body["model"] != MODEL:
            return self.fail(404, "not_found_error", "model: " + body["model"])
        sampling = {k: body[k] for k in ("temperature", "top_p", "top_k") if k in body}
        if len(sampling) > 1 or sampling.get("temperature", 1) != 1 or sampling.get("top_p", 0.99) != 0.99 or "top_k" in sampling:
            return self.fail(400, "invalid_request_error", f"sampling not accepted for this model: {sampling}")
        if faults["left"]:
            faults["left"] -= 1
            return self.fail(429, "rate_limit_error", "slow down")
        blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
        if any(b["type"] == "thinking" and SIGNATURES.get(b["signature"]) != b["thinking"] for b in blocks):
            return self.fail(400, "invalid_request_error", "invalid signature in thinking block")
        step = sum(b["type"] == "tool_result" for b in blocks)
        import base64

        sig = base64.b64encode(os.urandom(700)).decode()
        SIGNATURES[sig] = f"Thought {step}."
        fresh, cached = 500 + step, 4000 * step
        events = [
            (
                "message_start",
                dict(
                    message=dict(
                        id=f"msg_{step}",
                        type="message",
                        role="assistant",
                        model=MODEL,
                        content=[],
                        stop_reason=None,
                        stop_sequence=None,
                        usage=dict(
                            input_tokens=fresh,
                            cache_creation_input_tokens=100,
                            cache_read_input_tokens=cached,
                            output_tokens=1,
                            service_tier="standard",
                        ),
                    )
                ),
            ),
            ("content_block_start", dict(index=0, content_block=dict(type="thinking", thinking="", signature=""))),
            ("ping", {}),
            ("content_block_delta", dict(index=0, delta=dict(type="thinking_delta", thinking=f"Thought {step}."))),
            ("content_block_delta", dict(index=0, delta=dict(type="signature_delta", signature=sig))),
            ("content_block_stop", dict(index=0)),
        ]
        if step < len(PLAN):
            args = json.dumps(dict(command=PLAN[step], description="Next step"))
            events += [
                ("content_block_start", dict(index=1, content_block=dict(type="tool_use", id=f"toolu_{step:04d}", name="Bash", input={}))),
                ("content_block_delta", dict(index=1, delta=dict(type="input_json_delta", partial_json=args[:20]))),
                ("content_block_delta", dict(index=1, delta=dict(type="input_json_delta", partial_json=args[20:]))),
                ("content_block_stop", dict(index=1)),
            ]
        else:
            events += [
                ("content_block_start", dict(index=1, content_block=dict(type="text", text=""))),
                ("content_block_delta", dict(index=1, delta=dict(type="text_delta", text="Done."))),
                ("content_block_stop", dict(index=1)),
            ]
        events += [
            (
                "message_delta",
                dict(
                    delta=dict(stop_reason="tool_use" if step < len(PLAN) else "end_turn", stop_sequence=None),
                    usage=dict(input_tokens=fresh, cache_creation_input_tokens=100, cache_read_input_tokens=cached, output_tokens=40),
                ),
            ),
            ("message_stop", {}),
        ]
        if FAULT == "cut" and step == 1:
            events = events[:4]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for name, data in events:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(dict(data, type=name))}\n\n".encode())
            self.wfile.flush()
        self.close_connection = True
        vendor_log.append(f"200 step {step}")


vendor = ThreadingHTTPServer(("127.0.0.1", 0), Anthropic)
threading.Thread(target=vendor.serve_forever, daemon=True).start()


class Relay(BaseHTTPRequestHandler):
    """Where the real key lives: on the host, outside the VM. Fixed destination, fixed headers."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        assert self.path == "/v1/messages", self.path
        assert not any(h in self.headers for h in ("Authorization", "x-api-key"))
        conn = http.client.HTTPConnection("127.0.0.1", vendor.server_address[1], timeout=30)
        conn.request("POST", "/v1/messages", body, {"x-api-key": VENDOR_KEY, "anthropic-version": "2023-06-01", "Content-Type": "application/json"})
        reply = conn.getresponse()
        data = reply.read()
        self.send_response(reply.status)
        self.send_header("Content-Type", reply.getheader("Content-Type"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        conn.close()


class Ready(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        data = b'{"ready": true, "collector_ns": 0}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


for rel, entry in fixtures.get("S1")["files"].items():
    path = Path("/input" if rel == fixtures.TASK_FILE else "/workspace", rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(entry["data"])
profile = json.loads(compile_profile("dev-strict").canonical)["profile"]
config = DockerOrchestrator._build_gateway_config(None, profile, mock_url=None, upstream_url=None, upstream_model="unused")
print("allowed models today:", json.dumps(config["logical_models"]))
work = Path(tempfile.mkdtemp(prefix="chain-"))
for name in ("home", "tmp", "config"):
    (work / name).mkdir()
config["logical_models"][MODEL] = {k: (MODEL if v == "unused" else v) for k, v in config["logical_models"]["coder"].items()}
config["logical_models"] = json.loads(json.dumps(config["logical_models"]).replace('"unused"', f'"{MODEL}"'))
config["upstreams"]["local"]["pi_socket"] = str(work / "relay.sock")
config["limits"]["max_inflight_per_key"] = 1
config["benchmark_sampling"] = SAMPLING == "fixed"  # True in every live run today
config["limits"].update(RELAY_LIMITS, upstream_timeout_s=LONGEST_REPLY_S + 30)
for name, handler in (("relay.sock", Relay), ("ready.sock", Ready)):
    threading.Thread(target=publish_unix_server(str(work / name), handler).serve_forever, daemon=True).start()
store = SQLiteStore(str(work / "gw.db"))
gateway = GatewayService(config=config, store=store, barrier_enabled=True, barrier_socket=str(work / "ready.sock"))
host, port = gateway.start(port=0)
key = store.issue_key(
    sandbox_id="sim", task_id="task-sim", data_class="internal", budget_tokens=30_000_000, models=[MODEL], rpm=profile["rpm"], bind_ip="127.0.0.1"
)
env = dict(PATH="/usr/local/bin:/usr/bin:/bin", HOME=str(work / "home"), TMPDIR=str(work / "tmp"), DO_NOT_TRACK="1", LANG="C.UTF-8")
env.update(
    p.split("=", 1)
    for p in Path(REPO, "images/harnesses/claude-code/Dockerfile")
    .read_text()
    .split("ENV DO_NOT_TRACK=1")[1]
    .split("\n\n")[0]
    .replace("\\\n", " ")
    .split()
)
env.update(
    ANTHROPIC_BASE_URL=f"http://{host}:{port}", ANTHROPIC_AUTH_TOKEN=key, CLAUDE_CONFIG_DIR=str(work / "config"), ANTHROPIC_DEFAULT_HAIKU_MODEL=MODEL
)
subprocess.run(["chown", "-R", "10001:10001", *(str(work / n) for n in ("home", "tmp", "config")), "/workspace", "/input"], check=True)
os.chmod(work, 0o755)
args = [MODEL if a == "coder" else a for a in registry.HARNESS_TASK_ARGS[MODE]]
done = subprocess.run(
    ["setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--no-new-privs", CLAUDE, *args],
    cwd="/workspace",
    env=env,
    stdin=subprocess.DEVNULL,
    capture_output=True,
    text=True,
    timeout=170,
)
tests = subprocess.run(["python3", "-B", "-m", "unittest", "discover", "-s", "tests"], cwd="/workspace", capture_output=True).returncode == 0
print(f"=== {MODE} {SAMPLING} {FAULT or 'no fault'}: client exit {done.returncode}, S1 solved {tests}; vendor saw {vendor_log}")
if done.returncode:
    print("   client:", (done.stdout + done.stderr)[-300:].replace(key, "[KEY]"))
for e in [e for e in gateway.audit_events if e.get("event") == "llm.request"]:
    print("   gateway:", {k: e.get(k) for k in ("decision", "deny_reason", "http.status", "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens")})
print("   ledger:", [(c["state"], c["actual"]) for c in store.list_calls("sim")])
print(
    "   vendor key visible to the client:",
    any(VENDOR_KEY in p.read_text(errors="replace") for n in ("home", "tmp", "config") for p in (work / n).rglob("*") if p.is_file())
    or VENDOR_KEY in str(env) + done.stdout + done.stderr,
)
gateway.stop()
store.close()
shutil.rmtree(work, ignore_errors=True)
