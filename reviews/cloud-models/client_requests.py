"""What do the pinned claude and codex send when they are told to use their own vendor's model, and does the
gateway of the repository let it through? A local recorder answers with scripted replies. No vendor is contacted, no real key exists.

  client_requests.py claude|codex MODEL [native|cache|normal|noagents]
    native: without the switches that the box uses to quiet Claude Code for Radiance     cache: only prompt caching switched on
    normal: Claude Code without --bare     noagents: sub-agents of Codex switched off with agents.enabled
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import AIBOX, OUT, path  # noqa: E402

REPO = str(AIBOX)
sys.path.insert(0, REPO)
from benchmark import fixtures  # noqa: E402
from gateway.server import load_config, rebuild_anthropic, rebuild_responses  # noqa: E402
from gateway.store import Refused  # noqa: E402
from images.harnesses import registry  # noqa: E402
from mockllm.mock_llm import _anthropic_sse, _responses_sse  # noqa: E402

CLIENT, MODEL, NATIVE = sys.argv[1], sys.argv[2], "native" in sys.argv[3:]
BIN = path("CLAUDE_BIN", "claude 2.1.355") if CLIENT == "claude" else path("CODEX_BIN", "bin/codex of the npm package, 0.179.0")
FIX = (
    "python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
    "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\nprint('FIXED')\nPY"
)
PLAN = ["cat /input/TASK.md", FIX, "cd /workspace && python3 -B -m unittest discover -s tests 2>&1 | tail -n 3"]
seen = []


class Recorder(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        seen.append(dict(method="GET", path=self.path))
        self.answer(404, b'{"error":{"type":"not_found","message":"not found"}}', "application/json")

    do_HEAD = do_GET

    def answer(self, status, data, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append(dict(method="POST", path=self.path, body=body, headers={k.lower(): v for k, v in self.headers.items()}))
        if "count_tokens" in self.path:
            return self.answer(404, b'{"error":{"type":"not_found","message":"not found"}}', "application/json")
        if self.path.startswith("/v1/messages"):
            blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
            step = sum(b["type"] == "tool_result" for b in blocks)
            tools = [dict(name="Bash", arguments=dict(command=PLAN[step], description="Next step"))] if step < len(PLAN) and body.get("tools") else []
            data = b"".join(
                c
                for c, _ in _anthropic_sse(
                    dict(text="" if tools else "Done.", tools=tools, chunk_size=4096, thinking="Next step."), body["model"], 900, 40
                )
            )
            data = (
                data.replace(b"toolu_0", b"toolu_0%d" % step)
                .replace(b"msg-mock", b"msg-mock-%d" % step)
                .replace(b'"signature": ""', b'"signature": "c2lnbmF0dXJl"')
            )
        else:
            step = sum(i.get("type") in ("function_call_output", "custom_tool_call_output") for i in body["input"])
            tools = [dict(name="exec_command", arguments=dict(cmd=PLAN[step]))] if step < len(PLAN) else []
            data = b"".join(
                c for c, _ in _responses_sse(dict(text="Checking." if tools else "Done.", tools=tools, chunk_size=4096), body["model"], 900, 40)
            )
            data = data.replace(b"call_0", b"call_0-%d" % step).replace(b"_mock", b"_mock%d" % step)
        self.answer(200, data, "text/event-stream")


def paths(node, path=""):
    """Names and types only, never content."""
    if isinstance(node, dict) and not path.endswith((".input_schema", ".input", ".parameters")):
        for key, value in node.items():
            yield from paths(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for item in node:
            yield from paths(item, path + "[]")
    else:
        yield path


server = ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_address[1]}"
work = Path(tempfile.mkdtemp(prefix="vendor-"))
for folder in ("/workspace", "/input"):  # made by the earlier simulation of this session
    Path(folder).mkdir(exist_ok=True)
for rel, entry in fixtures.get("S1")["files"].items():
    file = Path("/input" if rel == fixtures.TASK_FILE else "/workspace", rel)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(entry["data"])
key = "sk-sbx-" + "simulated0" * 3
env = dict(PATH="/usr/local/bin:/usr/bin:/bin", HOME=str(work / "home"), TMPDIR=str(work / "tmp"), DO_NOT_TRACK="1", LANG="C.UTF-8")
if CLIENT == "claude":
    text = Path(REPO, "images/harnesses/claude-code/Dockerfile").read_text()
    block = text.split("ENV DO_NOT_TRACK=1")[1].split("\n\n")[0].replace("\\\n", " ")
    env.update(pair.split("=", 1) for pair in block.split())  # the switches of the box, read from its Dockerfile
    if NATIVE:
        for name in ("DISABLE_PROMPT_CACHING", "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS", "CLAUDE_CODE_EFFORT_LEVEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL"):
            env.pop(name, None)
    env.update(ANTHROPIC_BASE_URL=url, ANTHROPIC_AUTH_TOKEN=key, CLAUDE_CONFIG_DIR=str(work / "config"))
    if "cache" in sys.argv[3:]:
        env.pop("DISABLE_PROMPT_CACHING", None)
        env.pop("ANTHROPIC_DEFAULT_HAIKU_MODEL", None)
    args = [MODEL if a == "coder" else a for a in registry.HARNESS_TASK_ARGS["claude-normal" if "normal" in sys.argv[3:] else "claude-bare"]]
else:
    script = Path(REPO, "images/harnesses/codex/run.sh").read_text()
    config = script.split('config = f"""')[1].split('"""')[0].replace("{base_url}", url + "/v1").replace('model = "coder"', f'model = "{MODEL}"', 1)
    (work / "codex").mkdir()
    if "noagents" in sys.argv[3:]:
        config = config.replace("features.goals = false", "agents.enabled = false\nfeatures.goals = false", 1).replace(
            "features.multi_agent = false\n", "", 1
        )
    (work / "codex/config.toml").write_text(config)
    env.update(CODEX_HOME=str(work / "codex"), OPENAI_API_KEY=key)
    args = list(registry.HARNESS_TASK_ARGS["codex"])
for name in ("home", "tmp", "config"):
    (work / name).mkdir(exist_ok=True)
subprocess.run(["chown", "-R", "10001:10001", str(work), "/workspace", "/input"], check=True)
done = subprocess.run(
    ["setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--no-new-privs", str(BIN), *args],
    cwd="/workspace",
    env=env,
    stdin=subprocess.DEVNULL,
    capture_output=True,
    text=True,
    timeout=180,
)
server.shutdown()
tests = subprocess.run(["python3", "-B", "-m", "unittest", "discover", "-s", "tests"], cwd="/workspace", capture_output=True).returncode == 0
posts = [r for r in seen if r["method"] == "POST" and "count_tokens" not in r["path"]]
limits = load_config()["limits"] | dict(responses_default_max_tokens=64000)
rebuild = rebuild_anthropic if CLIENT == "claude" else rebuild_responses


def place(request):
    return f"{request['method']} {request['path'].split('?')[0]}"


print(
    f"=== {CLIENT} --model {MODEL}{' (native switches)' if NATIVE else ''}: exit {done.returncode}, task solved {tests}, "
    f"{len(posts)} model calls, other requests: {sorted(set(map(place, seen)) - set(map(place, posts)))}"
)
if done.returncode or not posts:
    print("   client said:", (done.stderr or done.stdout)[-500:].replace(key, "[KEY]"))
for n, r in enumerate(posts, 1):
    try:
        rebuild(dict(r["body"]), limits)
        verdict = "accepted"
    except Refused as err:
        verdict = f"{err.status} {err.code}: {err.message}"
    print(f"   call {n}: gateway {verdict}")
first = posts[0] if posts else dict(body={}, headers={})
print("   top-level fields:", sorted(first["body"]))
for name in ("thinking", "output_config", "context_management", "reasoning", "text", "include", "service_tier", "max_tokens", "store"):
    if name in first["body"]:
        print(f"   {name}:", json.dumps(first["body"][name])[:200])
print("   tools:", [f"{t.get('type', 'client')}:{t.get('name')}" for t in first["body"].get("tools", [])])
print(
    "   additional tools:",
    [
        f"{t['name']}.{u['name']}({u['type']})"
        for i in first["body"].get("input", [])
        if i.get("type") == "additional_tools"
        for t in i["tools"]
        for u in t.get("tools", [])
    ],
)
print(
    "   headers of note:",
    {k: v for k, v in first["headers"].items() if k.startswith(("anthropic", "openai", "x-app", "x-codex", "session")) and "id" not in k},
)
extra = sorted(
    {
        p
        for r in posts
        for p in paths(r["body"])
        if any(s in p for s in ("cache_control", "signature", "encrypted", "strict", "format", "defer", "eager"))
    }
)
print("   special fields anywhere:", extra)
(OUT / f"requests-{CLIENT}-{MODEL}{'-native' if NATIVE else ''}.json").write_text(json.dumps([dict(path=r["path"], body=r["body"]) for r in posts]))
shutil.rmtree(work, ignore_errors=True)
