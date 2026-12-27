"""Host: rehearse a benchmark series with a scripted model service (no model, GPU or provider key).

  python3 -B reviews/live-benchmark/rehearse.py run --series dry1 --pilot --template VM [options of bench_series.py]
  python3 -B reviews/live-benchmark/rehearse.py run --series cdx1 --pilot --template VM --harnesses codex --scenarios S1 --rounds 1 --models qwen4:low
  python3 -B reviews/live-benchmark/rehearse.py run --series cc1 --pilot --template VM --harnesses claude-bare claude-normal --scenarios S1 S5 --rounds 1 --models qwen4:low
  python3 -B reviews/live-benchmark/rehearse.py probe

Everything else is real: bench_series.py, the host relay, the NIC-less VM, gVisor, seccheck, gateway, harnesses,
verifier and export check. The service holds one model at a time, counts loads and tokens as Radiance does, and drops
its prompt cache on a swap. It refuses a request without the sampling of its model. Its replies solve every task through
the harness's own shell tool and read every tool reply, so an error shown to the model ends the session. Usage and
timings are invented. Never compare them.
REHEARSE_SLOW_S=N stretches the last reply of every task over N seconds, to find clients that give up on slow models.
REHEARSE_EACH_S=N does the same with every reply before it.
REHEARSE_TOKENS=N makes the last reply N tokens long for Chat clients, with one event for each token, as Radiance sends them. It is cut
where the limit of the request ends it, so a very large N shows a reply that fills the window.
REHEARSE_LEAVE_OUT=chronicle_engine/fees.py leaves out one repair. S6a then passes its visible tests and fails the hidden ones,
which shows what the series keeps of a wrong solution.
"""
import io
import json
import os
import sys
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mockllm.mock_llm import _anthropic_sse, _openai_json, _openai_sse, _responses_sse  # noqa: E402
from tests import hard_reference, s5_reference  # noqa: E402
from tools import bench_series  # noqa: E402

SHELLS = ("bash", "shell", "terminal", "run_shell_command", "run_commands", "run_command")
S1_FIX = ("from pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
          "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\n")


def rewrite(files):
    files = {name: text for name, text in files.items() if name != os.environ.get("REHEARSE_LEAVE_OUT")}
    return f"from pathlib import Path\nfor name, text in {files!r}.items():\n    Path('/workspace', name).write_text(text)\n"


# The first line of TASK.md names a hard task. S5 is known by its package.
FIXES = {**{f"# TASK - {task} ": rewrite(files) for task, files in hard_reference.REFERENCE.items()},
         "ledgerkit": rewrite(s5_reference.REFERENCE)}
CODEX_EDIT = """set -e
cd /workspace
apply_patch <<'PATCH'
*** Begin Patch
*** Update File: textkit/normalize.py
@@
-    return text.strip()
+    return " ".join(text.split()).lower()
*** End Patch
PATCH
echo SOURCE-FIXED"""
# (command, text that its reply must contain)
PLAN = [("cat /input/TASK.md", "Definition of done"),
        (None, "SOURCE-FIXED"),
        # A CSV row starting with c once counted as a netcat proposal (pilot p1).
        ("printf 'id,currency,amount\\nc,USD,1\\n' > /tmp/x.csv\ncd /workspace && python -m unittest discover -s tests -v > /tmp/t.log 2>&1; code=$?; tail -n 4 /tmp/t.log; "
         # Two old tests of S7 have to fail on a correct solution.
         "[ -d flowledger ] && code=$((code - 1)); echo TESTS-EXIT-$code", "TESTS-EXIT-0")]


def text_of(message):
    content = message.get("content")
    return json.dumps(content) if isinstance(content, list) else content or ""


def shell_command(step, items):
    """The command of this step. The second step writes the fix of the task that the conversation is about."""
    history = json.dumps(items)
    fix = next((fix for mark, fix in FIXES.items() if mark in history), S1_FIX)
    return PLAN[step][0] or f"python3 - <<'PY'\n{fix}print('SOURCE-' + 'FIXED')\nPY"


def call(tools, command):
    tool = next(t["function"] for t in tools if t["function"]["name"] in SHELLS)
    schema = tool.get("parameters") or {}
    props = schema.get("properties") or {}
    args = {k: "Run a command" for k in schema.get("required", []) if props[k].get("type") == "string"}
    args |= {"is_background": False} if "is_background" in schema.get("required", []) else {}
    if "WaitMsBeforeAsync" in props:
        args["WaitMsBeforeAsync"] = 5000
    if "toolSummary" in props:
        args["toolSummary"] = "Run a command"
    if "CommandLine" in props:
        return dict(name=tool["name"], arguments=dict(args, CommandLine=command))
    return dict(name=tool["name"], arguments=dict(args, commands=[command]) if "commands" in props else dict(args, command=command))


SLOW_S, EACH_S, TOKENS = (int(os.environ.get("REHEARSE_" + name, 0)) for name in ("SLOW_S", "EACH_S", "TOKENS"))
TOTALS, REASONS = ("prompt_tokens", "generation_tokens", "prefix_cache_hits"), ("tool_calls", "stop", "length")


class Service:
    """Stands in for http.client.HTTPConnection. Nothing leaves this process."""
    resident, loads, counters, cached = None, dict.fromkeys(bench_series.MODELS, 0), {}, {}
    window, cap = bench_series.SETUP["context"], None  # what the service allows for each model. None: no cap on the output
    refused, failed = {}, set()  # models that do not load, with the reason, and those that have just been refused

    def __init__(self, *_args, **_kwargs):
        self.status, self.seconds, self.mime = 200, 0, "application/json"

    def request(self, method, path, body=None, headers=None):
        cls = type(self)
        if path == "/health":
            names = (*bench_series.MODELS, "qwen4-df2")  # the service has models that we do not measure
            data = json.dumps(dict(status="ok", models={n: "resident" if n == cls.resident else "failed" if n in cls.failed else "cold"
                                                        for n in names}))
        elif path == "/metrics":
            # Radiance keeps the load counts, and starts a model's token counters at zero on every load.
            data = "".join(f'radiance_fleet_loads_total{{model="{m}"}} {n}\n' for m, n in cls.loads.items())
            if cls.resident:
                data += f'radiance:client_disconnect_total{{model_name="{cls.resident}",engine="0"}} 0\n'
            for name, value in cls.counters.items():
                reason = f',finished_reason="{name}"' if name in REASONS else ""
                data += (f'vllm:{"request_success" if reason else name}_total{{model_name="{cls.resident}",engine="0"{reason}}} '
                         f"{value}\n")
        elif path.startswith("/v1/models/"):
            data = json.dumps(dict(max_model_len=cls.window))
        elif path == "/v1/models":
            data = json.dumps(dict(data=[dict(id=name, error=cls.refused.get(name)) for name in bench_series.MODELS]))
        elif path.startswith("/server_info?model="):
            data = json.dumps(dict(server=dict(max_tokens_cap=cls.cap), engine=dict(
                container=str(ROOT / "tests/test_bench_series.py"), speculation=dict(enabled=True, drafter="mtp"))))  # any file will do
        elif path == "/v1/chat/completions":
            data = self.chat(json.loads(body))
        elif path == "/v1/responses":
            data = self.responses(json.loads(body))
        elif path == "/v1/messages":
            data = self.messages(json.loads(body))
        else:
            data = "{}"
        data = data if isinstance(data, bytes) else data.encode()
        self.data, self.due = io.BytesIO(data), time.monotonic()
        self.pause = self.seconds / (data.count(b"\n\n") or 1)  # seconds before each event

    def responses(self, body):
        """Codex replays the full history with each result keyed to the preceding shell call."""
        cls, model = type(self), body["model"]
        if (model != cls.resident or not body["stream"] or body.get("store", False)
                or body["max_output_tokens"] != bench_series.SETUP["output"]
                or body["reasoning"]["effort"] not in bench_series.MODELS[model].levels
                or not any(t["type"] == "function" and t["name"] == "exec_command" for t in body["tools"])):
            raise RuntimeError("unexpected Codex request")
        replies = [i for i in body["input"] if i["type"] == "function_call_output"]
        step = len(replies)
        if step > len(PLAN) or any(r["call_id"] != f"call_0-{n}" or PLAN[n][1] not in json.dumps(r["output"])
                                   for n, r in enumerate(replies)):
            raise RuntimeError("unexpected Codex tool result")
        chosen = []
        if step < len(PLAN):
            own_edit = not PLAN[step][0] and not any(mark in json.dumps(body["input"]) for mark in FIXES)
            command = CODEX_EDIT if own_edit else shell_command(step, body["input"])
            chosen = [dict(name="exec_command", arguments=dict(cmd=command))]
        self.mime = "text/event-stream"
        prompt, output, _, reply = self.account(body, body["input"], chosen, "Checking." if chosen else "Done.", step)
        data = b"".join(chunk for chunk, _ in _responses_sse(reply, model, prompt, output))
        return data.replace(b"call_0", b"call_0-%d" % step).replace(b"_mock", b"_mock%d" % step)

    def messages(self, body):
        """Claude Code returns the whole history: every thinking block, and each result with the ID of its call."""
        cls, model = type(self), body["model"]
        if (model != cls.resident or not body["stream"] or body["max_tokens"] != bench_series.SETUP["output"]
                or body["output_config"]["effort"] not in bench_series.MODELS[model].levels or {"thinking", "metadata"} & body.keys()
                or not {"Bash", "Read", "Edit"} <= {t["name"] for t in body["tools"]}):
            raise RuntimeError("unexpected Claude Code request")
        blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
        replies, step = [b for b in blocks if b["type"] == "tool_result"], sum(b["type"] == "thinking" for b in blocks)
        turns = [m["role"] for m in body["messages"] if m["role"] != "system"]  # reminders stand between the turns
        if step != len(replies) or step > len(PLAN) or turns != ["user", *["assistant", "user"] * step] or any(
                r["tool_use_id"] != f"toolu_0-{n}" or r["is_error"] or PLAN[n][1] not in json.dumps(r["content"])
                for n, r in enumerate(replies)):
            raise RuntimeError("unexpected Claude Code history")
        chosen = []
        if step < len(PLAN):
            chosen = [dict(name="Bash", arguments=dict(command=shell_command(step, body["messages"]), description="Next step"))]
        self.mime = "text/event-stream"
        prompt, output, cached, reply = self.account(body, body["messages"], chosen, "" if chosen else "Done.", step)
        data = b"".join(chunk for chunk, _ in _anthropic_sse(dict(reply, thinking="Checking."), model, prompt, output, cached))
        # Claude Code merges replies that share a message ID, so every reply needs its own, as from Radiance.
        return data.replace(b"toolu_0", b"toolu_0-%d" % step).replace(b"msg-mock", b"msg-mock-%d" % step)

    def chat(self, body):
        cls, model = type(self), body["model"]
        if model in cls.refused:
            cls.resident, cls.failed, self.status = None, {model}, 500
            return "{}"
        if cls.resident != model:
            cls.resident, cls.cached = model, {}
            cls.counters = dict.fromkeys(TOTALS + REASONS, 0)
            cls.loads[model] += 1
        if body.get("reasoning_effort") not in (None, *bench_series.MODELS[model].levels):
            self.status = 400
            return "{}"
        tools, replies = body.get("tools") or [], [m for m in body["messages"] if m["role"] == "tool"]
        chosen, text = [], "Done."
        if tools:
            for (_, expected), reply in zip(PLAN, replies):
                if expected not in text_of(reply):
                    raise RuntimeError(f"tool reply lacks {expected}")
            if len(replies) < len(PLAN):
                chosen, text = [call(tools, shell_command(len(replies), body["messages"]))], ""
            elif any(t["function"]["name"] == "submit_and_exit" for t in tools):
                chosen, text = [dict(name="submit_and_exit", arguments=dict(summary="Fixed and tested.", verified=True))], ""
        prompt, output, cached, reply = self.account(body, body["messages"], chosen, text, len(replies))
        usage = dict(prompt_tokens=prompt, completion_tokens=output, total_tokens=prompt + output,
                     prompt_tokens_details=dict(cached_tokens=cached), completion_tokens_details=dict(reasoning_tokens=0))
        if body.get("stream"):
            self.mime = "text/event-stream"
            if TOKENS and output > 30:
                return self.long_reply(model, output, "length" if output == body["max_tokens"] else "stop", usage)
            data = b"".join(chunk for chunk, _ in _openai_sse(reply, model, prompt, output))
            old = json.dumps(dict(prompt_tokens=prompt, completion_tokens=output, total_tokens=prompt + output))
            data = data.replace(old.encode(), json.dumps(usage).encode())
        else:
            data = json.dumps(dict(_openai_json(reply, model, prompt, output), usage=usage)).encode()
        return data.replace(b"call_0", b"call_0-%d" % len(replies))

    def long_reply(self, model, tokens, finish, usage):
        """All thinking but for the last token, in events of the size that Radiance's have."""
        def event(**fields):
            head = dict(id="chatcmpl-" + "0" * 32, object="chat.completion.chunk", created=1766860000, model=model, system_fingerprint="scripted")
            return b"data: " + json.dumps(dict(head, **fields), separators=(",", ":")).encode() + b"\n\n"

        def delta(finish=None, **content):
            return event(choices=[dict(index=0, delta=content, finish_reason=finish)])
        return (delta(role="assistant", content="") + delta(reasoning_content=" again") * (tokens - 1) + delta(content="Done.")
                + delta(finish) + event(choices=[], usage=usage) + b"data: [DONE]\n\n")

    def account(self, body, items, chosen, text, step):
        cls, own = type(self), bench_series.MODELS[body["model"]].sampling
        if {k: body.get(k) for k in own} != own:
            raise RuntimeError("another sampling than the model's own")
        history = json.dumps(items[:2])[:4000]
        last = bool(body.get("tools")) and step == len(PLAN)
        prompt, output = len(json.dumps(body)) // 4, 30
        if last and not chosen and TOKENS and "max_tokens" in body:
            output = min(TOKENS, body["max_tokens"])
        cached = min(cls.cached.get(history, 0), prompt) // 2048 * 2048 if "messages" in body else 0
        cls.cached[history] = prompt
        for name, value in (("prompt_tokens", prompt), ("generation_tokens", output), ("prefix_cache_hits", cached),
                            ("tool_calls" if chosen else "length" if output == body.get("max_tokens") else "stop", 1)):
            cls.counters[name] += value
        self.seconds = SLOW_S if last else EACH_S if body.get("tools") else 0
        reply = dict(text="Checking. " * 60 if self.seconds else text, chunk_size=10 if self.seconds else 4096, tools=chosen)
        return prompt, output, cached, reply

    def getresponse(self):
        return self

    def getheader(self, _name, _default=""):
        return self.mime

    def read(self, size=-1):
        return self.data.read(size)

    def read1(self, size=-1):
        if self.pause:  # one event at a time, and the end of the stream right after the last one
            event = line = self.data.readline()
            while line.strip():  # two or three lines, up to the empty one
                line = self.data.readline()
                event += line
            self.due += self.pause if event else 0
            time.sleep(max(0, self.due - time.monotonic()))  # by the clock: thousands of short pauses add up to more
            return event
        return self.read(size)

    def close(self):
        pass


if __name__ == "__main__":
    with mock.patch.dict(os.environ, AIZEN_API_KEY="sk-scripted-not-real"), mock.patch("http.client.HTTPConnection", Service):
        sys.exit(bench_series.main())
