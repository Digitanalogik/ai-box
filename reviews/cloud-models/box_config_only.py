"""Option A: only configuration. The gateway itself calls the cloud, through its existing data class "cloud"."""

import json, os, subprocess, sys, tempfile, time, urllib.request
from common import AIBOX, HERE, OUT

sys.path.insert(0, str(AIBOX))
from gateway.server import GatewayService, load_config
from gateway.store import SQLiteStore

W = OUT / "config_only"
W.mkdir(parents=True, exist_ok=True)
(W / "faults.json").write_text("{}")
(W / "faults.log.jsonl").unlink(missing_ok=True)
srv = subprocess.Popen([sys.executable, "-I", str(HERE / "box_service.py"), "openrouter", "8011", str(W / "faults.json")])
time.sleep(0.7)
cfg = load_config()
cfg["upstreams"]["openrouter"] = {"provider": "openrouter", "base_url": "http://127.0.0.1:8011/api/v1", "api_key_env": "OPENROUTER_API_KEY"}
cfg["logical_models"]["coder"]["cloud"] = ["openrouter", "qwen/qwen4-35b-a3b"]
cfg["benchmark_sampling"] = True
os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-" + "0" * 64


def post(url, key, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


with tempfile.TemporaryDirectory() as tmp:
    store = SQLiteStore(tmp + "/g.db")
    gw = GatewayService(config=cfg, store=store, barrier_enabled=False)
    h, p = gw.start(port=0)
    url = f"http://{h}:{p}/v1/chat/completions"
    key = store.issue_key(sandbox_id="s", task_id="t", data_class="cloud", budget_tokens=2_000_000, models=["coder"], rpm=60)
    tools = [{"type": "function", "function": {"name": "bash", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}}]
    s, text = post(url, key, dict(model="coder", stream=True, max_tokens=1000, tools=tools, messages=[dict(role="user", content="hi")]))
    ev = gw.audit_events[-1]
    print(
        "turn 1:",
        s,
        {
            k: ev.get(k)
            for k in (
                "decision",
                "gen_ai.provider.name",
                "gen_ai.response.model",
                "gen_ai.usage.input_tokens",
                "gen_ai.usage.output_tokens",
                "gen_ai.response.finish_reasons",
            )
        },
    )
    print(
        "   cost recorded anywhere in the audit event:", any("cost" in k for k in ev), "| served-by provider recorded:", "DeepInfra" in json.dumps(ev)
    )
    history = [
        dict(role="user", content="hi"),
        dict(
            role="assistant",
            content=None,
            reasoning="I should...",
            tool_calls=[dict(id="c", type="function", function=dict(name="bash", arguments="{}"))],
        ),
        dict(role="tool", tool_call_id="c", content="ok"),
    ]
    s, text = post(url, key, dict(model="coder", stream=True, max_tokens=1000, tools=tools, messages=history))
    print("turn 2 (reasoning replayed):", s, text[:140])
    log = [json.loads(l) for l in (W / "faults.log.jsonl").read_text().splitlines()]
    print("on the wire:", {k: log[0][k] for k in ("path", "model", "provider", "auth", "fields")})
    gw.stop()
    store.close()
srv.terminate()
from orchestrator.docker_driver import RunConfig

for label, fn in (("driver RunConfig(data_class='cloud')", lambda: RunConfig(task_id="t", data_class="cloud")),):
    try:
        fn()
        print(label, "accepted")
    except ValueError as e:
        print(label, "->", e)
