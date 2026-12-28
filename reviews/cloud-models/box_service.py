"""A model service on loopback that speaks one of two dialects.

  radiance     what the box talks to today: reasoning_content, timings, one finish_reason, /metrics, /health, /props
  openrouter   the documented OpenRouter wire format: SSE comments, reasoning + reasoning_details, the finish_reason
               repeated on the usage chunk, usage.cost, /generation, /key, numeric error codes, errors inside a 200

The scripted "model" solves task S1 through the client's own bash tool, one call per turn, and thinks before each call.
With the fault `two_calls` its first reply holds two calls. `receipt` spoils OpenRouter's own record of a call: another `model`, another `id`,
`no_cost`, or `lag`, where the balance of the key comes late.
Faults are switched on with a JSON file, so that a test can change them between runs.
"""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIALECT, PORT, CONTROL = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
LOG = CONTROL.with_suffix(".log.jsonl")
FIX = (
    "python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
    "p.write_text(p.read_text().replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\nprint('SOURCE-' + 'FIXED')\nPY"
)
PLAN = [
    ("cat /input/TASK.md", "I should read the task first."),
    (FIX, "The function only strips. It has to collapse spaces and lower the case."),
    ("cd /workspace && python3 -m unittest discover -s tests 2>&1 | tail -n 3", "Now I run the tests."),
]
LOCK = threading.Lock()
STATE = dict(counters={}, generations={}, usage=0.0, n=0)
PRICE_IN, PRICE_OUT = 0.02e-6, 0.15e-6  # USD per token. Test rates, lower than any price in costs.py, so that the price ceiling holds.


def control():
    try:
        return json.loads(CONTROL.read_text())
    except (OSError, ValueError):
        return {}


def note(**fields):
    with LOCK, LOG.open("a") as out:
        out.write(json.dumps(fields) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, status, obj, headers=()):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path
        if DIALECT == "openrouter":
            if "/generation?id=" in path:
                found = STATE["generations"].get(path.rpartition("=")[2])
                return self.reply(200, dict(data=found)) if found else self.reply(404, dict(error=dict(code=404, message="not found")))
            if path.endswith("/key"):
                limit = None if control().get("key_without_limit") else 5
                return self.reply(
                    200, dict(data=dict(label="sim", limit=limit, limit_remaining=5 - STATE["usage"], usage=STATE["usage"], is_management_key=False))
                )
            return self.reply(404, dict(error=dict(code=404, message="Not Found")))
        c = STATE["counters"]
        if path == "/health":
            return self.reply(200, dict(status="ok", models=dict(qwen4="resident")))
        if path == "/metrics":
            text = 'radiance_fleet_loads_total{model="qwen4"} 1\nradiance:client_disconnect_total{model_name="qwen4",engine="0"} 0\n'
            for name in ("prompt_tokens", "generation_tokens", "prefix_cache_hits"):
                text += f'vllm:{name}_total{{model_name="qwen4",engine="0"}} {c.get(name, 0)}\n'
            for name in ("stop", "tool_calls", "length"):
                text += f'vllm:request_success_total{{model_name="qwen4",engine="0",finished_reason="{name}"}} {c.get(name, 0)}\n'
            return self.reply(200, text.encode())
        if path.startswith("/v1/models/"):
            return self.reply(200, dict(max_model_len=262144))
        if path.startswith("/server_info"):
            return self.reply(200, dict(server=dict(max_tokens_cap=None)))
        return self.reply(200, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with LOCK:
            STATE["n"] += 1
            number = STATE["n"]
        faults = control()
        fault = faults.get(str(number)) or faults.get("all") or {}
        last_assistant = next((m for m in reversed(body["messages"]) if m["role"] == "assistant"), {})
        note(
            n=number,
            path=self.path,
            model=body.get("model"),
            max_tokens=body.get("max_tokens"),
            fault=fault,
            fields=sorted(k for k in body if k != "messages"),
            roles=[m["role"] for m in body["messages"]],
            assistant_fields=sorted(last_assistant),
            auth=bool(self.headers.get("Authorization")),
            provider=body.get("provider"),
            headers={k: v for k, v in self.headers.items() if k.lower().startswith(("x-", "http-ref"))},
            sampling={k: body.get(k) for k in ("temperature", "top_p", "top_k", "min_p", "repetition_penalty", "reasoning_effort", "seed")},
        )
        if "status" in fault:  # an error before the stream starts
            return self.reply(
                fault["status"],
                dict(
                    error=dict(
                        code=fault["status"],
                        message=fault.get("message", "Provider returned error"),
                        metadata=dict(error_type=fault.get("type", "rate_limit_exceeded")),
                    )
                ),
                [("Retry-After", str(fault["retry_after"]))] if "retry_after" in fault else [],
            )
        if fault.get("json_error_200"):
            return self.reply(200, dict(error=dict(code=502, message="Provider returned error")))
        step = sum(m["role"] == "tool" for m in body["messages"])
        command, thought = PLAN[step] if step < len(PLAN) else (None, "All tests pass.")
        command = fault.get("command", command)
        prompt = len(json.dumps(body)) // 4
        output = 40
        finish = "tool_calls" if command else "stop"
        with LOCK:
            c = STATE["counters"]
            for name, value in (("prompt_tokens", prompt), ("generation_tokens", output), (finish, 1)):
                c[name] = c.get(name, 0) + value
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        gen = f"gen-sim-{number}"
        if DIALECT == "openrouter":
            self.send_header("X-Generation-Id", gen)
        self.end_headers()
        call = dict(index=0, id=f"call_{number}", type="function", function=dict(name="bash", arguments=json.dumps(dict(command=command))))
        (self.openrouter if DIALECT == "openrouter" else self.radiance)(body, gen, thought, call if command else None, prompt, output, finish, fault)
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

    def raw(self, data):
        self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
        self.wfile.flush()

    def event(self, obj):
        self.raw(b"data: " + json.dumps(obj).encode() + b"\n\n")

    def radiance(self, body, gen, thought, call, prompt, output, finish, fault):
        head = dict(id=gen, object="chat.completion.chunk", created=1, model=body["model"], system_fingerprint="sim")

        def delta(reason=None, **content):
            self.event(dict(head, choices=[dict(index=0, delta=content, finish_reason=reason)]))

        delta(role="assistant", content="")
        for word in thought.split(" "):
            delta(reasoning_content=word + " ")
        if call:
            delta(tool_calls=[call])
        else:
            delta(content="Done.")
        delta(finish)
        self.event(
            dict(
                head,
                choices=[],
                usage=dict(
                    prompt_tokens=prompt,
                    completion_tokens=output,
                    total_tokens=prompt + output,
                    prompt_tokens_details=dict(cached_tokens=0),
                    completion_tokens_details=dict(reasoning_tokens=10),
                ),
                timings=dict(predicted_n=output, predicted_ms=200),
            )
        )
        self.raw(b"data: [DONE]\n\n")

    def openrouter(self, body, gen, thought, call, prompt, output, finish, fault):
        provider = fault.get("served_by") or (body.get("provider") or {}).get("only", ["DeepInfra"])[0]
        head = dict(id=gen, provider=provider, model=body["model"], object="chat.completion.chunk", created=1)

        def delta(reason=None, **content):
            self.event(dict(head, choices=[dict(index=0, delta=content, finish_reason=reason, native_finish_reason=reason, logprobs=None)]))

        for _ in range(fault.get("comments", 2)):
            self.raw(b": OPENROUTER PROCESSING\n\n")
            time.sleep(fault.get("comment_s", 0))
        for word in thought.split(" "):
            plain = {} if fault.get("details_only") else dict(reasoning=word + " ")
            details = (
                {} if fault.get("no_details") else dict(reasoning_details=[dict(type="reasoning.text", text=word + " ", format="unknown", index=0)])
            )
            delta(role="assistant", content="", **plain, **details)
            if fault.get("cut"):  # the provider dies after the first thought
                error = dict(code=502, message="Provider disconnected unexpectedly", metadata=dict(error_type="provider_unavailable"))
                self.event(dict(head, error=error, choices=[dict(index=0, delta=dict(role="assistant", content=""), finish_reason="error")]))
                if fault["cut"] == "with_done":
                    self.raw(b"data: [DONE]\n\n")
                self.book(gen, body, provider, prompt, 1, "error", cancelled=False)
                return
        if call:
            delta(role="assistant", content="", tool_calls=[call])
            if control().get("two_calls") and not any(m["role"] == "tool" for m in body["messages"]):
                extra = dict(name="bash", arguments=json.dumps(dict(command=PLAN[1][0])))
                delta(role="assistant", content="", tool_calls=[dict(call, index=1, id=call["id"] + "b", function=extra)])
        else:
            delta(role="assistant", content="Done.")
        delta(finish, role="assistant", content="")
        cost = prompt * PRICE_IN + output * PRICE_OUT
        self.book(gen, body, provider, prompt, output, finish, cancelled=False)
        # The usage chunk repeats the finish_reason (documented deviation from OpenAI).
        self.event(
            dict(
                head,
                choices=[dict(index=0, delta=dict(role="assistant", content=""), finish_reason=finish, native_finish_reason=finish)],
                usage=dict(
                    prompt_tokens=prompt,
                    completion_tokens=output,
                    total_tokens=prompt + output,
                    cost=cost,
                    is_byok=False,
                    prompt_tokens_details=dict(cached_tokens=0, cache_write_tokens=0),
                    cost_details=dict(
                        upstream_inference_cost=None,
                        upstream_inference_prompt_cost=prompt * PRICE_IN,
                        upstream_inference_completions_cost=output * PRICE_OUT,
                    ),
                    completion_tokens_details=dict(reasoning_tokens=10),
                ),
            )
        )
        self.raw(b"data: [DONE]\n\n")

    @staticmethod
    def book(gen, body, provider, prompt, output, finish, cancelled):
        cost, odd = prompt * PRICE_IN + output * PRICE_OUT, control().get("receipt", {})
        with LOCK:
            STATE["usage"] += 0 if odd.get("lag") else cost
            STATE["generations"][gen] = dict(
                id=odd.get("id", gen),
                model=odd.get("model", body["model"]),
                provider_name=provider,
                native_tokens_prompt=prompt,
                native_tokens_completion=output,
                native_tokens_cached=0,
                total_cost=None if odd.get("no_cost") else cost,
                finish_reason=finish,
                cancelled=cancelled,
                data_region="global",
            )


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # the relay closed the connection on purpose
        if not isinstance(sys.exc_info()[1], (ConnectionError, OSError)):
            super().handle_error(request, client_address)


if __name__ == "__main__":
    server = Server(("127.0.0.1", PORT), Handler)
    if len(sys.argv) > 4:  # a certificate for openrouter.ai from the test CA
        import ssl

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(sys.argv[4] + "/srv.pem", sys.argv[4] + "/srv.key")
        server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()
