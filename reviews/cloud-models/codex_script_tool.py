"""Codex as gpt-6.3-astra works through a script tool, `functions.exec`. Does that tool run when only the `codex` binary is installed?

  unshare -n python3 -B lo_up.py python3 -B codex_script_tool.py full|alone      alone: as in the box's image, without codex-code-mode-host beside it
A local recorder plays the model. No vendor, no real key. Afterwards every recorded request goes through the gateway's own check.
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

from common import AIBOX, OUT, path as program  # noqa: E402

REPO = str(AIBOX)
sys.path.insert(0, REPO)
from benchmark import fixtures  # noqa: E402
from images.harnesses import registry  # noqa: E402
from mockllm.mock_llm import _responses_frame, _responses_sse  # noqa: E402

LAYOUT = sys.argv[1]
SRC = program("CODEX_BIN", "bin/codex of the npm package, 0.179.0")
FIX = (
    "python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
    "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\nprint('FIXED')\nPY"
)
PLAN = ["cat /input/TASK.md", FIX, "cd /workspace && python3 -B -m unittest discover -s tests 2>&1 | tail -n 3"]
bodies = []


def script_call(step, model):
    source = f"const r = await tools.exec_command({json.dumps(dict(cmd=PLAN[step]))}); text(r.output);"
    item = dict(
        type="custom_tool_call", id=f"ctc_{step}", call_id=f"call_{step}", namespace="functions", name="exec", input=source, status="completed"
    )
    base = dict(id=f"resp_{step}", object="response", created=1, model=model)
    usage = dict(
        input_tokens=900,
        input_tokens_details=dict(cached_tokens=0),
        output_tokens=40,
        output_tokens_details=dict(reasoning_tokens=0),
        total_tokens=940,
    )
    events = [
        ("response.created", dict(response=dict(base, status="created"))),
        ("response.output_item.added", dict(output_index=0, item=dict(item, input="", status="in_progress"))),
        ("response.custom_tool_call_input.delta", dict(item_id=item["id"], output_index=0, delta=source)),
        ("response.custom_tool_call_input.done", dict(item_id=item["id"], output_index=0, input=source)),
        ("response.output_item.done", dict(output_index=0, item=item)),
        ("response.completed", dict(response=dict(base, status="completed", output=[item], usage=usage))),
    ]
    return b"".join(_responses_frame(name, dict(data, type=name)) for name, data in events)


class Recorder(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        bodies.append(body)
        step = sum(i.get("type") == "custom_tool_call_output" for i in body["input"])
        data = (
            script_call(step, body["model"])
            if step < len(PLAN)
            else b"".join(c for c, _ in _responses_sse(dict(text="Done.", tools=[], chunk_size=4096), body["model"], 900, 40))
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


server = ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
threading.Thread(target=server.serve_forever, daemon=True).start()
work = Path(tempfile.mkdtemp(prefix="codemode-"))
for name in ("home", "tmp", "codex", "bin"):
    (work / name).mkdir()
binary = SRC
if LAYOUT == "alone":
    binary = work / "bin/codex"
    shutil.copy2(SRC, binary)
for rel, entry in fixtures.get("S1")["files"].items():
    path = Path("/input" if rel == fixtures.TASK_FILE else "/workspace", rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(entry["data"])
config = Path(REPO, "images/harnesses/codex/run.sh").read_text().split('config = f"""')[1].split('"""')[0]
config = config.replace("{base_url}", f"http://127.0.0.1:{server.server_address[1]}/v1").replace('model = "coder"', 'model = "gpt-6.3-astra"', 1)
config = config.replace("features.multi_agent = false\n", "agents.enabled = false\n")
(work / "codex/config.toml").write_text(config)
env = dict(
    PATH="/usr/local/bin:/usr/bin:/bin",
    HOME=str(work / "home"),
    TMPDIR=str(work / "tmp"),
    DO_NOT_TRACK="1",
    LANG="C.UTF-8",
    CODEX_HOME=str(work / "codex"),
    OPENAI_API_KEY="sk-sbx-" + "simulated0" * 3,
)
subprocess.run(["chown", "-R", "10001:10001", str(work), "/workspace", "/input"], check=True)
done = subprocess.run(
    ["setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--no-new-privs", str(binary), *registry.HARNESS_TASK_ARGS["codex"]],
    cwd="/workspace",
    env=env,
    stdin=subprocess.DEVNULL,
    capture_output=True,
    text=True,
    timeout=180,
)
tests = subprocess.run(["python3", "-B", "-m", "unittest", "discover", "-s", "tests"], cwd="/workspace", capture_output=True).returncode == 0
print(f"=== {LAYOUT}: exit {done.returncode}, {len(bodies)} model calls, task solved {tests}")
for item in bodies[-1]["input"]:
    if item.get("type") in ("custom_tool_call", "custom_tool_call_output"):
        shown = {k: (v if k != "output" else json.dumps(v)[:260]) for k, v in item.items() if k != "input"}
        print("   ", shown)
warn = [line for line in (done.stderr + done.stdout).splitlines() if any(w in line.lower() for w in ("code mode", "code-mode", "code_mode", "host"))]
print("   client lines about the helper:", warn[:4])
(OUT / f"requests-codex-script-{LAYOUT}.json").write_text(json.dumps(bodies))
server.shutdown()
shutil.rmtree(work, ignore_errors=True)
