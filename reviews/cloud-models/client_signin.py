"""What does the unmodified client do with a SUBSCRIPTION sign-in when only one local address is reachable?

Every token here is made up in this file. Run it inside `unshare -n` so that no vendor can be reached at all:
  unshare -n python3 -B lo_up.py python3 -B client_signin.py claude-normal|claude-bare|codex|codex-provider
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import AIBOX, path  # noqa: E402

REPO = str(AIBOX)
sys.path.insert(0, REPO)
from images.harnesses import registry  # noqa: E402
from mockllm.mock_llm import _anthropic_sse, _responses_sse  # noqa: E402

CASE = sys.argv[1]
CLAUDE, CODEX = path("CLAUDE_BIN", "claude 2.1.355"), path("CODEX_BIN", "bin/codex of the npm package, 0.179.0")
try:  # prove that this process has no way out
    socket.create_connection(("1.1.1.1", 443), 2)
    raise SystemExit("this shell has a network; run it under unshare -n")
except OSError as err:
    print(f"=== {CASE}: outside world: {err}")

b64 = lambda obj: base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
now = int(time.time())
claims = {
    "iss": "simulated",
    "sub": "simulated-user",
    "email": "nobody@example.invalid",
    "iat": now,
    "exp": now + 9 * 86400,
    "https://api.openai.com/auth": {"chatgpt_plan_type": "plus", "chatgpt_account_id": "acct-simulated", "chatgpt_user_id": "user-simulated"},
}
FAKE_JWT = ".".join((b64({"alg": "RS256", "typ": "JWT"}), b64(claims), "c2ltdWxhdGVk"))
FAKE_CLAUDE = "sk-ant-oat01-" + "SIMULATED" * 9
seen = []


class Recorder(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        seen.append(("GET", self.path, {k.lower(): v for k, v in self.headers.items()}, {}))
        self.answer(404, b'{"error":{"type":"not_found","message":"not found"}}')

    do_HEAD = do_GET

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        seen.append(("POST", self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        if self.path.startswith("/v1/messages") and "count_tokens" not in self.path:
            data = b"".join(
                c for c, _ in _anthropic_sse(dict(text="Done.", tools=[], chunk_size=4096, thinking="Next."), body.get("model", "m"), 900, 40)
            )
            return self.answer(200, data, "text/event-stream")
        if self.path.rstrip("/").endswith("/responses"):
            data = b"".join(c for c, _ in _responses_sse(dict(text="Done.", tools=[], chunk_size=4096), body.get("model", "m"), 900, 40))
            return self.answer(200, data, "text/event-stream")
        self.answer(404, b'{"error":{"type":"not_found","message":"not found"}}')


server = ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_address[1]}"
work = Path(tempfile.mkdtemp(prefix="signin-"))
for name in ("home", "tmp", "config", "codex", "ws"):
    (work / name).mkdir()
env = dict(PATH="/usr/local/bin:/usr/bin:/bin", HOME=str(work / "home"), TMPDIR=str(work / "tmp"), DO_NOT_TRACK="1", LANG="C.UTF-8")
if CASE.startswith("claude"):
    text = Path(REPO, "images/harnesses/claude-code/Dockerfile").read_text()
    env.update(p.split("=", 1) for p in text.split("ENV DO_NOT_TRACK=1")[1].split("\n\n")[0].replace("\\\n", " ").split())
    env.pop("ANTHROPIC_DEFAULT_HAIKU_MODEL", None)
    env.update(ANTHROPIC_BASE_URL=url, CLAUDE_CONFIG_DIR=str(work / "config"), CLAUDE_CODE_OAUTH_TOKEN=FAKE_CLAUDE)
    args = [str(CLAUDE)] + ["claude-opus-5-6" if a == "coder" else a for a in registry.HARNESS_TASK_ARGS[CASE]]
else:
    (work / "codex/auth.json").write_text(
        json.dumps(
            dict(
                auth_mode="chatgpt",
                OPENAI_API_KEY=None,
                last_refresh=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
                tokens=dict(id_token=FAKE_JWT, access_token=FAKE_JWT, refresh_token="simulated-refresh", account_id="acct-simulated"),
            )
        )
    )
    config = Path(REPO, "images/harnesses/codex/run.sh").read_text().split('config = f"""')[1].split('"""')[0].replace("{base_url}", url + "/v1")
    config = config.replace('model = "coder"', 'model = "gpt-6.3-astra"', 1)
    if CASE == "codex":  # the built-in provider, with the documented switch for the ChatGPT address
        config = config.replace(
            'model_provider = "sandbox"\n', f'chatgpt_base_url = "{url}/backend-api/"\ncli_auth_credentials_store = "file"\n'
        ).split("[model_providers.sandbox]")[0]
    else:  # our own address, but signed in with ChatGPT
        config = config.replace('env_key = "OPENAI_API_KEY"', "requires_openai_auth = true")
    (work / "codex/config.toml").write_text(config)
    env.update(CODEX_HOME=str(work / "codex"))
    args = [str(CODEX), *registry.HARNESS_TASK_ARGS["codex"]]
subprocess.run(["chown", "-R", "10001:10001", str(work)], check=True)
try:
    done = subprocess.run(
        ["setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--no-new-privs", *args],
        cwd=work / "ws",
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
    )
    code, out = done.returncode, (done.stdout + done.stderr)
except subprocess.TimeoutExpired as err:
    code, out = "timeout", ((err.stdout or b"") + (err.stderr or b"")).decode(errors="replace")
mask = lambda s: s.replace(FAKE_CLAUDE, "[CLAUDE SUBSCRIPTION TOKEN]").replace(FAKE_JWT, "[CHATGPT TOKEN]")
print(f"   exit {code}; the client said: {mask(out)[-420:]!r}")
for method, path, headers, body in seen:
    keep = {
        k: mask(v)
        for k, v in headers.items()
        if k in ("authorization", "x-api-key", "anthropic-beta", "chatgpt-account-id", "originator", "openai-beta")
    }
    print(f"   {method} {path} model={body.get('model')} fields={len(body)} {keep}")
print("   token on disk or in the environment of the client:", "environment" if CASE.startswith("claude") else "file auth.json")
shutil.rmtree(work, ignore_errors=True)
