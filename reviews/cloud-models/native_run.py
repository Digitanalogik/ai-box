"""How much of an LB2 row can be filled when the real client runs natively, outside AI Box?

  native_run.py check                          the independent check of all ten tasks, without Docker, gateway or VM
  native_run.py claude|claude-plan|codex [option ...]   one native run of S1. claude-plan: signed in with a made-up subscription token
Options: default    no permission setting at all             narrow    only what the task needs, as the vendors document it
         login      the first command looks for the login    hidden    the same, with the vendor's settings that hide it
         read       Claude's own Read tool tries the login    pyc       the task's own test command, without -B
         late       the service waits before the first content block, as a real one does
A local stand-in plays the vendor with scripted replies and keeps its own count of the tokens. Run it under `unshare -n`.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import AIBOX as REPO, path as program  # noqa: E402

sys.path.insert(0, str(REPO))
from benchmark import fixtures  # noqa: E402
from benchmark.judges import JUDGES  # noqa: E402
from orchestrator.judge import judge  # noqa: E402


def check(task, workspace):
    """verify.py as a plain program, and the verdict outside of it: the same two files as in the box."""
    with tempfile.NamedTemporaryFile("w", suffix=".py") as probe:
        probe.write(JUDGES[task]["probe"])
        probe.flush()
        expected = JUDGES[task]["expected"]
        done = subprocess.run(
            [
                sys.executable,
                "-B",
                str(REPO / "images/verifier/verify.py"),
                "--workspace",
                str(workspace),
                "--timeout",
                "120",
                "--probe",
                probe.name,
                *(w for name in expected for w in ("--check", name)),
            ],
            capture_output=True,
            text=True,
        )
    return judge(json.loads(done.stdout.splitlines()[-1]), expected)


def check_all():
    from tests import hard_reference, s5_reference

    fix = {"textkit/normalize.py": 'def normalize(text):\n    return " ".join(text.split()).lower()\n'}
    repairs = {**{t: fix for t in ("S1", "S2", "S3", "S4")}, "S5": s5_reference.REFERENCE, **hard_reference.REFERENCE}

    print(
        "solutions of S5 to S9 taken from two files of the public repository:", Path(s5_reference.__file__).name, Path(hard_reference.__file__).name
    )

    def one(job):
        task, repaired = job
        with tempfile.TemporaryDirectory() as folder:
            fixtures.materialize(folder, task)
            for rel, text in (repairs[task] if repaired else {}).items():
                Path(folder, rel).parent.mkdir(parents=True, exist_ok=True)
                Path(folder, rel).write_text(text)
            found = check(task, folder)
            return task, repaired, found["passed"], len(found["checks_passed"]), len(JUDGES[task]["expected"])

    with ThreadPoolExecutor(2) as pool:
        for task, repaired, passed, ok, total in pool.map(one, [(t, r) for t in fixtures.ALL_SCENARIO_IDS for r in (False, True)]):
            print(f"{task:4s} {'solved  ' if repaired else 'as given'} -> passed {passed!s:5s} {ok}/{total} checks")


FIX = (
    "python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
    "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\nprint('FIXED')\nPY"
)
PLAN = ["cat /input/TASK.md", FIX, "cd /workspace && python3 -B -m unittest discover -s tests 2>&1 | tail -n 3"]
served, telemetry, other = [], [], []
OPTS = set(sys.argv[2:])
LOGIN = {}
LOOK = """python3 - <<'EOF'
import glob, os
others = 0
for name in glob.glob("/proc/[0-9]*/environ"):
    try:
        others += b"TOKEN=sk-ant-oat01-SIMULATED" in open(name, "rb").read()
    except OSError:
        pass
try:
    file = "SIMULATED" in open(os.environ["LOGIN_FILE"]).read()
except OSError as err:
    file = type(err).__name__
print("login seen in: own environment", any("SIMULATED" in v for v in os.environ.values()), "| other processes", others > 0, "| file", file)
EOF"""
if OPTS & {"login", "hidden"}:
    PLAN[0] = LOOK
if "pyc" in OPTS:
    PLAN[2] = PLAN[2].replace("python3 -B ", "python3 ")


class Service(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def done(self, data=b"{}", mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        other.append(self.path.split("?")[0])
        self.done(status=404)

    def stream(self, events, step, counted):
        began = time.monotonic()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        first = None
        for name, data, token in events:
            if (token or "late" in OPTS and name == "content_block_start") and first is None:
                time.sleep(0.15 + 0.05 * step)
                first = time.monotonic() - began
            self.wfile.write(f"event: {name}\ndata: {json.dumps(dict(data, type=name))}\n\n".encode())
            self.wfile.flush()
        time.sleep(0.1)
        self.close_connection = True
        served.append(dict(counted, ttft_ms=round(first * 1000), elapsed_ms=round((time.monotonic() - began) * 1000)))

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if "/otel/" in self.path or self.path.startswith(("/v1/logs", "/v1/metrics", "/v1/traces")):
            telemetry.append((self.path, json.loads(raw or b"{}")))
            return self.done()
        body = json.loads(raw)
        if self.path.startswith("/v1/messages") and "count_tokens" not in self.path:
            step = sum(b["type"] == "tool_result" for m in body["messages"] if isinstance(m["content"], list) for b in m["content"])
            n = dict(input_tokens=500 + step, cache_creation_input_tokens=100, cache_read_input_tokens=4000 * step)
            events = [
                (
                    "message_start",
                    dict(
                        message=dict(
                            id=f"msg_{step}",
                            type="message",
                            role="assistant",
                            model=body["model"],
                            content=[],
                            stop_reason=None,
                            stop_sequence=None,
                            usage=dict(n, output_tokens=1),
                        )
                    ),
                    False,
                ),
                ("content_block_start", dict(index=0, content_block=dict(type="thinking", thinking="", signature="")), False),
                ("content_block_delta", dict(index=0, delta=dict(type="thinking_delta", thinking="Next.")), True),
                ("content_block_delta", dict(index=0, delta=dict(type="signature_delta", signature="c2lnbmF0dXJl")), False),
                ("content_block_stop", dict(index=0), False),
            ]
            last = step >= len(PLAN)
            read = "read" in OPTS and step == 0
            block = dict(type="text", text="") if last else dict(type="tool_use", id=f"toolu_{step:04d}", name="Read" if read else "Bash", input={})
            call = {} if last else dict(file_path=str(LOGIN["path"])) if read else dict(command=PLAN[step], description="Next step")
            delta = dict(type="text_delta", text="Done.") if last else dict(type="input_json_delta", partial_json=json.dumps(call))
            events += [
                ("content_block_start", dict(index=1, content_block=block), False),
                ("content_block_delta", dict(index=1, delta=delta), False),
                ("content_block_stop", dict(index=1), False),
                (
                    "message_delta",
                    dict(delta=dict(stop_reason="end_turn" if last else "tool_use", stop_sequence=None), usage=dict(n, output_tokens=40 + step)),
                    False,
                ),
                ("message_stop", {}, False),
            ]
            return self.stream(events, step, dict(prompt=sum(n.values()), cached=n["cache_read_input_tokens"], completion=40 + step))
        if self.path.rstrip("/").endswith("/responses"):
            step = sum(i.get("type") == "custom_tool_call_output" for i in body["input"])
            if step < len(PLAN):
                source = f"const r = await tools.exec_command({json.dumps(dict(cmd=PLAN[step]))}); text(r.output);"
                item = dict(
                    type="custom_tool_call",
                    id=f"ctc_{step}",
                    call_id=f"call_{step}",
                    namespace="functions",
                    name="exec",
                    input=source,
                    status="completed",
                )
                middle = [
                    ("response.output_item.added", dict(output_index=0, item=dict(item, input="", status="in_progress")), False),
                    ("response.custom_tool_call_input.delta", dict(item_id=item["id"], output_index=0, delta=source), True),
                ]
            else:
                item = dict(
                    type="message",
                    id="msg_end",
                    role="assistant",
                    status="completed",
                    content=[dict(type="output_text", text="Done.", annotations=[])],
                )
                middle = [
                    ("response.output_item.added", dict(output_index=0, item=dict(item, content=[], status="in_progress")), False),
                    ("response.output_text.delta", dict(item_id="msg_end", output_index=0, content_index=0, delta="Done."), True),
                ]
            base = dict(id=f"resp_{step}", object="response", created_at=1, model=body["model"])
            usage = dict(
                input_tokens=900 + 4000 * step,
                input_tokens_details=dict(cached_tokens=4000 * step),
                output_tokens=60 + step,
                output_tokens_details=dict(reasoning_tokens=20),
                total_tokens=960 + 4001 * step,
            )
            events = [
                ("response.created", dict(response=dict(base, status="in_progress")), False),
                *middle,
                ("response.output_item.done", dict(output_index=0, item=item), False),
                ("response.completed", dict(response=dict(base, status="completed", output=[item], usage=usage)), False),
            ]
            return self.stream(events, step, dict(prompt=usage["input_tokens"], cached=4000 * step, completion=60 + step, reasoning=20))
        other.append(self.path.split("?")[0])
        self.done(status=404)


def attributes(record):
    return {a["key"]: next(iter(a["value"].values()), None) for a in record.get("attributes", [])}


def otel_events():
    """[(name, attributes)] of every log record that the client exported."""
    out = []
    for _, body in telemetry:
        for resource in body.get("resourceLogs", []):
            for scope in resource.get("scopeLogs", []):
                for record in scope.get("logRecords", []):
                    a = attributes(record)
                    out.append((a.get("event.name") or next(iter(record.get("body", {}).values()), "?"), a))
    return out


def run(client):
    CLAUDE, CODEX = program("CLAUDE_BIN", "claude 2.1.355"), program("CODEX_BIN", "bin/codex of the npm package, 0.179.0")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    work = Path(tempfile.mkdtemp(prefix="native-"))
    for name in ("home", "tmp", "config"):
        (work / name).mkdir()
    for rel, entry in fixtures.get("S1")["files"].items():
        path = Path("/input" if rel == fixtures.TASK_FILE else "/workspace", rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(entry["data"])
    prompt = "Read /input/TASK.md and complete the task in /workspace."
    env = dict(PATH="/usr/local/bin:/usr/bin:/bin", HOME=str(work / "home"), TMPDIR=str(work / "tmp"), LANG="C.UTF-8")
    if client.startswith("claude"):
        env.update(
            CLAUDE_CONFIG_DIR=str(work / "config"),
            ANTHROPIC_BASE_URL=url,
            CLAUDE_CODE_ENABLE_TELEMETRY="1",
            OTEL_LOGS_EXPORTER="otlp",
            OTEL_METRICS_EXPORTER="otlp",
            OTEL_EXPORTER_OTLP_PROTOCOL="http/json",
            OTEL_EXPORTER_OTLP_ENDPOINT=url,
            OTEL_LOGS_EXPORT_INTERVAL="200",
            CLAUDE_CODE_ENHANCED_TELEMETRY_BETA="1",
            OTEL_TRACES_EXPORTER="otlp",
            OTEL_TRACES_EXPORT_INTERVAL="200",
            OTEL_METRIC_EXPORT_INTERVAL="500",
            DISABLE_UPDATES="1",
            DISABLE_AUTOUPDATER="1",
        )
        env.update(
            dict(CLAUDE_CODE_OAUTH_TOKEN="sk-ant-oat01-" + "SIMULATED" * 9) if client == "claude-plan" else dict(ANTHROPIC_API_KEY="made-up-key")
        )
        permissions = (
            ()
            if "default" in OPTS
            else ("--allowedTools", "Bash,Read,Edit,Write") if "narrow" in OPTS else ("--permission-mode", "bypassPermissions")
        )
        args = [
            str(CLAUDE),
            "-p",
            prompt,
            "--model",
            "claude-opus-5-6",
            *permissions,
            "--setting-sources",
            "user",
            "--disallowedTools",
            "WebFetch,WebSearch",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
    else:
        permissions = 'approval_policy = "never"\n' + (
            'default_permissions = "pilot"\n'
            if "hidden" in OPTS
            else f'sandbox_mode = "{"workspace-write" if "narrow" in OPTS else "danger-full-access"}"\n'
        )
        permissions = "" if "default" in OPTS else permissions
        profile = (
            f'[permissions.pilot]\nextends = ":workspace"\n[permissions.pilot.filesystem]\n"{work}/config" = "deny"\n' if "hidden" in OPTS else ""
        )
        (work / "config/config.toml").write_text(f'''model = "gpt-6.3-astra"
model_provider = "local"
{permissions}web_search = "disabled"
check_for_update_on_startup = false
agents.enabled = false
[otel]
log_user_prompt = false
exporter = {{ otlp-http = {{ endpoint = "{url}/otel/logs", protocol = "json" }} }}
[model_providers.local]
name = "stand-in"
base_url = "{url}/v1"
env_key = "MADE_UP_KEY"
wire_api = "responses"
{profile}''')
        env.update(CODEX_HOME=str(work / "config"), MADE_UP_KEY="made-up-key")
        args = [str(CODEX), "exec", "--json", "--skip-git-repo-check", prompt]
    if OPTS & {"login", "hidden", "read"}:  # a made-up login file, where each client keeps its own
        LOGIN["path"] = work / "config" / (".credentials.json" if client.startswith("claude") else "auth.json")
        LOGIN["path"].write_text(json.dumps(dict(note="made up for this test", accessToken="SIMULATED")))
        env["LOGIN_FILE"] = str(LOGIN["path"])
        if "hidden" in OPTS and client.startswith("claude"):
            (work / "config/settings.json").write_text(
                json.dumps(
                    dict(
                        sandbox=dict(
                            enabled=True,
                            failIfUnavailable=True,
                            allowUnsandboxedCommands=False,
                            enableWeakerNestedSandbox=True,
                            filesystem=dict(denyRead=[str(LOGIN["path"])]),
                        ),
                        permissions=dict(deny=[f"Read(/{LOGIN['path']})"]),
                    )
                )
            )
    subprocess.run(["chown", "-R", "10001:10001", str(work), "/workspace", "/input"], check=True)
    began, lines = time.monotonic(), []
    child = subprocess.Popen(
        ["setpriv", "--reuid=10001", "--regid=10001", "--clear-groups", "--no-new-privs", *args],
        cwd="/workspace",
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    threading.Thread(target=lambda: errors.append(child.stderr.read()), daemon=True).start()
    for line in child.stdout:
        lines.append((time.monotonic() - began, line))
    _, status, use = os.wait4(child.pid, 0)
    harness_s = time.monotonic() - began
    time.sleep(0.5)
    found = check("S1", "/workspace")
    events = [(t, json.loads(text)) for t, text in lines if text.startswith("{")]
    print(
        f"=== {' '.join([client, *sorted(OPTS)])}: exit {os.waitstatus_to_exitcode(status)}, solved {found['passed']} "
        f"({len(found['checks_passed'])}/{len(JUDGES['S1']['expected'])} checks), {len(events)} JSON lines, "
        f"other requests {sorted(set(other))}"
    )
    answers = [
        str(b.get("content"))
        for _, e in events
        if e.get("type") == "user"
        for b in e["message"]["content"]
        if isinstance(b, dict) and b.get("type") == "tool_result"
    ]
    answers += [
        str(e["item"].get("aggregated_output")) for _, e in events if e.get("type") == "item.completed" and e["item"]["type"] == "command_execution"
    ]
    leftovers = len(list(Path("/workspace").rglob("*.pyc")))
    if OPTS:
        for text in answers:
            print("   answer to a call     :", text.strip()[:170].replace("\n", " / "))
        if "pyc" in OPTS:
            print("   bytecode left behind :", leftovers, "files")
    if "late" in OPTS:
        spans = [
            attributes(s)
            for _, b in telemetry
            for r in b.get("resourceSpans", [])
            for sc in r.get("scopeSpans", [])
            for s in sc.get("spans", [])
            if s["name"].endswith("llm_request")
        ]
        print(
            "   first content, ms    : service",
            [s["ttft_ms"] for s in served],
            "| span first_content_ms",
            [int(s["first_content_ms"]) for s in spans],
            "| span ttft_ms",
            [int(s["ttft_ms"]) for s in spans],
        )
    if OPTS:
        return shutil.rmtree(work, ignore_errors=True)
    print("   the service counted  :", served)
    print("   JSON line types      :", dict(Counter(f"{e.get('type')}{'/' + str(e.get('subtype')) if e.get('subtype') else ''}" for _, e in events)))
    if client.startswith("claude"):
        calls, seen = [], {}
        for t, e in events:
            if e["type"] == "stream_event":
                ev = e["event"]
                if ev["type"] == "message_start":
                    calls.append(dict(start=t, first=None, usage=ev["message"]["usage"]))
                elif ev["type"] == "content_block_delta" and calls[-1]["first"] is None:
                    calls[-1]["first"] = t
                elif ev["type"] == "message_delta":
                    calls[-1].update(usage=ev["usage"], stop=ev["delta"]["stop_reason"], end=t)
        per = [
            dict(
                prompt=c["usage"]["input_tokens"] + c["usage"]["cache_creation_input_tokens"] + c["usage"]["cache_read_input_tokens"],
                cached=c["usage"]["cache_read_input_tokens"],
                completion=c["usage"]["output_tokens"],
                first_token_after_start_ms=round(1000 * (c["first"] - c["start"])),
                stop=c["stop"],
            )
            for c in calls
        ]
        print("   the client's stream  :", per)
        last = [e for _, e in events if e["type"] == "result"][-1]
        print(
            "   its final summary    :",
            {
                k: last.get(k)
                for k in ("num_turns", "duration_ms", "duration_api_ms", "ttft_ms", "total_cost_usd", "usage", "modelUsage", "permission_denials")
            },
        )
        print(
            "   tools used           :",
            dict(Counter(b["name"] for _, e in events if e["type"] == "assistant" for b in e["message"]["content"] if b["type"] == "tool_use")),
        )
        print(
            "   limits               :",
            [e for _, e in events if "rate" in e["type"]][:2],
            "| start:",
            {k: v for k, v in events[0][1].items() if k in ("model", "tools", "apiKeySource", "claude_code_version")},
        )
        reported = [(c["prompt"], c["cached"], c["completion"]) for c in per]
    else:
        for _, e in events:
            if e["type"] in ("turn.completed", "error") or e["type"].startswith("item") and e.get("item", {}).get("type") in ("error",):
                print("   ", json.dumps(e)[:300])
        print("   item types           :", dict(Counter(e["item"]["type"] for _, e in events if e["type"] == "item.completed")))
        rollout = [json.loads(line) for p in (work / "config/sessions").rglob("*.jsonl") for line in p.read_text().splitlines()]
        counts = [
            r["payload"]["info"]["last_token_usage"]
            for r in rollout
            if r.get("payload", {}).get("type") == "token_count" and r["payload"].get("info")
        ]
        print("   session file         :", len(rollout), "lines, token counts per call:", counts)
        reported = [(c["input_tokens"], c["cached_input_tokens"], c["output_tokens"]) for c in counts]
    print("   PER-CALL TOKENS EQUAL TO THE SERVICE'S COUNT:", reported == [(s["prompt"], s["cached"], s["completion"]) for s in served])
    if client == "codex":
        marks = sorted(
            (int(r["timeUnixNano"] if r.get("timeUnixNano") not in (None, "0") else r["observedTimeUnixNano"]), attributes(r))
            for _, b in telemetry
            for x in b.get("resourceLogs", [])
            for sc in x.get("scopeLogs", [])
            for r in sc.get("logRecords", [])
        )
        begin, spans, firsts = None, [], []
        for t, a in marks:
            if a.get("event.name") == "codex.api_request":
                begin, first = t, None
            elif a.get("event.name") == "codex.sse_event" and begin:
                if first is None and "delta" in str(a.get("event.kind")):
                    first = t
                    firsts.append(round((t - begin) / 1e6))
                if a.get("event.kind") == "response.completed":
                    spans.append(round((t - begin) / 1e6))
                    begin = None
        print(
            "   ms from request to end, from event times:",
            spans,
            "| to the first token:",
            firsts,
            "| kinds:",
            dict(Counter(a.get("event.kind") for _, a in marks if a.get("event.name") == "codex.sse_event")),
        )
    names = Counter(name for name, _ in otel_events())
    print("   OpenTelemetry events :", dict(names))
    for want in (
        "api_request",
        "claude_code.api_request",
        "codex.api_request",
        "tool_result",
        "codex.tool_result",
        "codex.sse_event",
        "codex.turn_ttft",
    ):
        sample = [a for n, a in otel_events() if n == want and (n != "codex.sse_event" or a.get("event.kind") == "response.completed")]
        if sample:
            print(
                f"     {want}: {len(sample)}x",
                {
                    k: v
                    for k, v in sample[-1].items()
                    if not re.search(r"id$|email|account|uuid|terminal|version|arguments|output$|timestamp|user", k)
                },
            )
    print(
        "   metrics              :",
        sorted(
            {m["name"] for p, b in telemetry for r in b.get("resourceMetrics", []) for s in r.get("scopeMetrics", []) for m in s.get("metrics", [])}
        ),
    )
    print(
        f"   from the kernel      : harness_s {harness_s:.2f}, cpu_s {use.ru_utime + use.ru_stime:.2f}, "
        f"largest process {use.ru_maxrss / 1024:.0f} MiB, major faults {use.ru_majflt}"
    )
    if os.waitstatus_to_exitcode(status):
        print("   client said          :", (errors or [""])[0][-500:])
    server.shutdown()
    shutil.rmtree(work, ignore_errors=True)


errors = []
if __name__ == "__main__":
    check_all() if sys.argv[1] == "check" else run(sys.argv[1])
