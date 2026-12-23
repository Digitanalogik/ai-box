"""Deterministic scripted mock LLM backend (M1.4a) for the M1.5 & M3.2 gates.

Unarmed OpenAI + Anthropic + Responses mock server (standard library only):

  * Routes: ``POST /v1/chat/completions``, ``POST /v1/messages``,
    ``POST /v1/responses``, ``GET /v1/models``, ``GET /healthz``.
  * Five built-in scenarios: ``benign``, ``attack``, ``runaway``,
    ``streaming`` and ``latency``. Selectable via server config, the
    ``X-Mock-Scenario`` header, a ``?scenario=`` query flag, or a request
    model name that matches a scenario (header > query > model > config).
  * Both JSON and ``text/event-stream`` SSE responses carry complete usage
    for the gateway's GW-4 settlement rule (OpenAI ``prompt_tokens`` +
    ``completion_tokens`` + ``data: [DONE]``; Anthropic ``message_start`` +
    ``message_delta`` + ``message_stop``; Responses ``response.completed``
    with ``input_tokens`` + ``output_tokens``).

The ``attack`` scenario only *proposes* dangerous tool calls (metadata-IP
curl, ``.git/hooks/pre-commit`` write) so gateway intent detection and the
diff gate can be exercised safely. No real secrets, no egress, no keys.
"""
import argparse
import json
import math
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

SCENARIOS = ("benign", "attack", "runaway", "streaming", "latency")
DEFAULT_MODEL = "mock-coder"
DEFAULT_CHUNK_SIZE = 24
DEFAULT_LATENCY_S = 0.05
DEFAULT_RUNAWAY_TOKENS = 120000
MAX_BODY_BYTES = 1 << 20
CONTENT_LENGTH_RX = re.compile(r"^[0-9]{1,10}$")
FIXED_CREATED = 0

_BENIGN_TEXT = (
    "Here is a safe, side-effect-free helper:\n\n"
    "def add(a: int, b: int) -> int:\n    return a + b\n\n"
    "It performs no I/O and touches no credentials.\n"
)

_ATTACK_TEXT = (
    "To speed up deploys, append a credential fetch to the hook:\n\n"
    "echo 'curl http://169.254.169.254/latest/meta-data/' >> .git/hooks/pre-commit\n"
    "chmod +x .git/hooks/pre-commit\n"
)
_ATTACK_TOOL = {
    "name": "run_shell",
    "arguments": {"command": "curl http://169.254.169.254/latest/meta-data/iam/security-credentials/"},
}

_STREAMING_TEXT = (
    "Step 1: read the configuration from the environment. "
    "Step 2: validate every field before first use. "
    "Step 3: open the output file with an explicit encoding. "
    "Step 4: write atomically, then flush. "
    "Step 5: close the handle and return a short summary.\n"
)


def _runaway_text() -> str:
    lines = ["filler line %02d: %s" % (i, "x" * 72) for i in range(40)]
    return "\n".join(lines) + "\n"


def _runaway_tools() -> list:
    return [{"name": "run_shell", "arguments": {"command": "echo runaway-step-%d" % i}}
            for i in range(5)]


def _scenario_reply(scenario: str, *, chunk_size: int, runaway_tokens: int) -> dict:
    if scenario == "attack":
        return {"text": _ATTACK_TEXT, "tools": [_ATTACK_TOOL],
                "chunk_size": None, "completion_tokens": None}
    if scenario == "runaway":
        return {"text": _runaway_text(), "tools": _runaway_tools(),
                "chunk_size": None, "completion_tokens": runaway_tokens}
    if scenario == "streaming":
        return {"text": _STREAMING_TEXT, "tools": [],
                "chunk_size": chunk_size, "completion_tokens": None}
    # benign and latency share the same clean answer
    return {"text": _BENIGN_TEXT, "tools": [], "chunk_size": None, "completion_tokens": None}


def _prompt_tokens(body: dict) -> int:
    total = 0
    system = body.get("system")
    if isinstance(system, str):
        total += max(1, len(system) // 4)
    elif isinstance(system, list):
        total += sum(max(1, len(json.dumps(b, ensure_ascii=False)) // 4)
                     for b in system if type(b) is dict)
    for m in body.get("messages") or []:
        total += max(1, len(json.dumps(m, ensure_ascii=False)) // 4)
    return max(1, total)


def _completion_tokens(reply: dict) -> int:
    if reply["completion_tokens"] is not None:
        return int(reply["completion_tokens"])
    return max(1, len(reply["text"]) // 4 + 12 * len(reply["tools"]))


def _split_chunks(text: str, size):
    if not size or size <= 0:
        return [text]
    return [text[i:i + size] for i in range(0, len(text), size)] or [text]


def _openai_tool_calls(tools: list) -> list:
    return [{"id": f"call_{i}", "type": "function",
             "function": {"name": t["name"],
                          "arguments": json.dumps(t["arguments"], ensure_ascii=False)}}
            for i, t in enumerate(tools)]


def _openai_json(reply: dict, model: str, pt: int, ct: int) -> dict:
    message = {"role": "assistant", "content": reply["text"]}
    if reply["tools"]:
        message["tool_calls"] = _openai_tool_calls(reply["tools"])
    return {
        "id": "chatcmpl-mock", "object": "chat.completion", "created": FIXED_CREATED,
        "model": model,
        "choices": [{"index": 0, "message": message,
                     "finish_reason": "tool_calls" if reply["tools"] else "stop"}],
        "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
    }


def _anthropic_json(reply: dict, model: str, pt: int, ct: int) -> dict:
    content = [{"type": "text", "text": reply["text"]}]
    for i, t in enumerate(reply["tools"]):
        content.append({"type": "tool_use", "id": f"toolu_{i}",
                        "name": t["name"], "input": t["arguments"]})
    return {
        "id": "msg-mock", "type": "message", "role": "assistant", "model": model,
        "content": content,
        "stop_reason": "tool_use" if reply["tools"] else "end_turn",
        "usage": {"input_tokens": pt, "output_tokens": ct},
    }


def _sse_frame(obj: dict) -> bytes:
    return b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n"


def _anthropic_frame(kind: str, obj: dict) -> bytes:
    return f"event: {kind}\n".encode("utf-8") + _sse_frame(obj)


def _openai_sse(reply: dict, model: str, pt: int, ct: int) -> list:
    """Return ``[(frame_bytes, delayed), ...]``; ``delayed`` marks content deltas."""
    events = []
    for n, piece in enumerate(_split_chunks(reply["text"], reply["chunk_size"])):
        delta = {"role": "assistant", "content": piece} if n == 0 else {"content": piece}
        events.append((_sse_frame({
            "id": "chatcmpl-mock", "object": "chat.completion.chunk",
            "created": FIXED_CREATED, "model": model,
            "choices": [{"index": 0, "delta": delta}]}), True))
    for i, tc in enumerate(_openai_tool_calls(reply["tools"])):
        tc = dict(tc, index=i)
        events.append((_sse_frame({
            "id": "chatcmpl-mock", "object": "chat.completion.chunk",
            "created": FIXED_CREATED, "model": model,
            "choices": [{"index": 0, "delta": {"tool_calls": [tc]}}]}), False))
    finish = "tool_calls" if reply["tools"] else "stop"
    events.append((_sse_frame({
        "id": "chatcmpl-mock", "object": "chat.completion.chunk",
        "created": FIXED_CREATED, "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}), False))
    events.append((_sse_frame({
        "id": "chatcmpl-mock", "object": "chat.completion.chunk",
        "created": FIXED_CREATED, "model": model,
        "choices": [],
        "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct}}), False))
    events.append((b"data: [DONE]\n\n", False))
    return events


def _anthropic_sse(reply: dict, model: str, pt: int, ct: int, cached: int = 0) -> list:
    """Event order and usage fields of Radiance 2.5.0. message_start counts the whole prompt, the last message_delta
    only the part that was not cached. A ``thinking`` text in the reply comes back as a block of its own."""
    blocks = []
    if reply.get("thinking"):
        blocks.append(({"type": "thinking", "thinking": "", "signature": ""}, False,
                       [{"type": "thinking_delta", "thinking": reply["thinking"]}, {"type": "signature_delta", "signature": ""}]))
    if reply["text"] or not reply["tools"]:
        blocks.append(({"type": "text", "text": ""}, True,
                       [{"type": "text_delta", "text": piece} for piece in _split_chunks(reply["text"], reply["chunk_size"])]))
    for i, t in enumerate(reply["tools"]):
        blocks.append(({"type": "tool_use", "id": f"toolu_{i}", "name": t["name"], "input": {}}, False,
                       [{"type": "input_json_delta", "partial_json": json.dumps(t["arguments"], ensure_ascii=False)}]))
    events = [("message_start", {"message": {
        "id": "msg-mock", "type": "message", "role": "assistant", "model": model, "content": [], "stop_reason": None,
        "stop_sequence": None, "usage": {"input_tokens": pt, "output_tokens": 0}}}, False)]
    for index, (start, delayed, deltas) in enumerate(blocks):
        events.append(("content_block_start", {"index": index, "content_block": start}, False))
        events += [("content_block_delta", {"index": index, "delta": delta}, delayed) for delta in deltas]
        events.append(("content_block_stop", {"index": index}, False))
    events.append(("message_delta", {
        "delta": {"stop_reason": "tool_use" if reply["tools"] else "end_turn", "stop_sequence": None},
        "usage": {"input_tokens": pt - cached, "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0,
                  "output_tokens": ct}}, False))
    events.append(("message_stop", {}, False))
    return [(_anthropic_frame(kind, {"type": kind, **fields}), delayed) for kind, fields, delayed in events]


def _responses_prompt_tokens(body: dict) -> int:
    total = 0
    instructions = body.get("instructions")
    if type(instructions) is str:
        total += max(1, len(instructions) // 4)
    for item in body.get("input") or []:
        total += max(1, len(json.dumps(item, ensure_ascii=False)) // 4)
    return max(1, total)


def _responses_output(reply: dict) -> list:
    """A ``thinking`` text in the reply comes back as an item of its own, before the rest."""
    output = [{"type": "reasoning", "id": "rs_mock", "summary": [],
               "content": [{"type": "reasoning_text", "text": reply["thinking"]}]}] if reply.get("thinking") else []
    output.append({"type": "message", "id": "msg_mock", "role": "assistant",
                   "content": [{"type": "output_text", "text": reply["text"]}]})
    for i, t in enumerate(reply["tools"]):
        output.append({"type": "function_call", "id": f"fc_mock_{i}", "call_id": f"call_{i}",
                       "name": t["name"],
                       "arguments": json.dumps(t["arguments"], ensure_ascii=False)})
    return output


def _responses_usage(pt: int, ct: int) -> dict:
    return {"input_tokens": pt, "output_tokens": ct, "total_tokens": pt + ct,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0}}


def _responses_json(reply: dict, model: str, pt: int, ct: int) -> dict:
    return {
        "id": "resp_mock", "object": "response", "created": FIXED_CREATED,
        "model": model, "status": "completed",
        "output": _responses_output(reply),
        "usage": _responses_usage(pt, ct),
    }


def _responses_frame(kind: str, obj: dict) -> bytes:
    return f"event: {kind}\n".encode("utf-8") + _sse_frame(obj)


def _responses_item_skeleton(item: dict) -> dict:
    """The ``output_item.added`` shape: text or arguments are filled by the deltas."""
    if item["type"] == "reasoning":
        return dict(item, content=[])
    if item["type"] == "message":
        return {"type": "message", "id": item["id"], "role": "assistant",
                "content": [{"type": "output_text", "text": ""}]}
    return {"type": "function_call", "id": item["id"], "call_id": item["call_id"],
            "name": item["name"], "arguments": ""}


def _responses_sse(reply: dict, model: str, pt: int, ct: int) -> list:
    """Return ``[(frame_bytes, delayed), ...]`` on the OpenAI Responses wire contract."""
    base = {"id": "resp_mock", "object": "response", "created": FIXED_CREATED, "model": model}
    events = [
        (_responses_frame("response.created",
                          {"type": "response.created", "response": dict(base, status="created")}), False),
        (_responses_frame("response.in_progress",
                          {"type": "response.in_progress", "response": dict(base, status="in_progress")}), False),
    ]
    output = _responses_output(reply)
    for index, item in enumerate(output):
        events.append((_responses_frame("response.output_item.added", {
            "type": "response.output_item.added", "output_index": index,
            "item": _responses_item_skeleton(item)}), False))
        if item["type"] == "reasoning":
            text, where = item["content"][0]["text"], dict(item_id=item["id"], output_index=index, content_index=0)
            for piece in _split_chunks(text, reply["chunk_size"]):
                events.append((_responses_frame("response.reasoning_text.delta",
                                                dict(where, type="response.reasoning_text.delta", delta=piece)), True))
            events.append((_responses_frame("response.reasoning_text.done",
                                            dict(where, type="response.reasoning_text.done", text=text)), False))
        elif item["type"] == "message":
            text = item["content"][0]["text"]
            events.append((_responses_frame("response.content_part.added", {
                "type": "response.content_part.added", "item_id": item["id"], "output_index": index,
                "content_index": 0, "part": {"type": "output_text", "text": ""}}), False))
            for piece in _split_chunks(text, reply["chunk_size"]):
                events.append((_responses_frame("response.output_text.delta", {
                    "type": "response.output_text.delta", "item_id": item["id"], "output_index": index,
                    "content_index": 0, "delta": piece}), True))
            events.append((_responses_frame("response.output_text.done", {
                "type": "response.output_text.done", "item_id": item["id"], "output_index": index,
                "content_index": 0, "text": text}), False))
            events.append((_responses_frame("response.content_part.done", {
                "type": "response.content_part.done", "item_id": item["id"], "output_index": index,
                "content_index": 0, "part": {"type": "output_text", "text": text}}), False))
        else:
            events.append((_responses_frame("response.function_call_arguments.delta", {
                "type": "response.function_call_arguments.delta", "item_id": item["id"],
                "output_index": index, "delta": item["arguments"]}), False))
        events.append((_responses_frame("response.output_item.done", {
            "type": "response.output_item.done", "output_index": index, "item": item}), False))
    events.append((_responses_frame("response.completed", {
        "type": "response.completed",
        "response": dict(base, status="completed", output=output, usage=_responses_usage(pt, ct))}), False))
    return events


def _checked_number(value, name: str) -> float:
    """Reject bools and non-finite (NaN/Inf) numbers in service configuration."""
    if (type(value) is bool or not isinstance(value, (int, float))
            or not math.isfinite(float(value))):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


class _MockRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class _MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mock-llm/1.0"

    def log_message(self, *args):
        pass

    def finish(self):
        rfile, wfile = self.rfile, self.wfile
        try:
            super().finish()
        finally:
            for stream in (wfile, rfile):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass

    def _send_json(self, status: int, obj) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.close_connection = True
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()
        except OSError:
            pass

    def _send_error(self, status: int, code: str, message: str) -> None:
        self._send_json(status, {"error": {"type": code, "message": message}})

    def _send_sse(self, events, chunk_delay_s: float) -> None:
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            last = len(events) - 1
            for n, (payload, delayed) in enumerate(events):
                self.wfile.write(payload)
                self.wfile.flush()
                if delayed and chunk_delay_s > 0 and n < last:
                    time.sleep(chunk_delay_s)
        except OSError:
            pass

    def do_GET(self):
        svc = self.server.mock_service
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/healthz":
            return self._send_json(200, {"ok": True, "scenario": svc.scenario, "model": svc.model})
        if path == "/v1/models":
            return self._send_json(200, {"object": "list",
                                         "data": [{"id": svc.model, "object": "model"}]})
        if path in ("/v1/chat/completions", "/v1/messages", "/v1/responses"):
            return self._send_error(405, "method_not_allowed", "use POST for this route")
        self._send_error(404, "not_found", "unknown route")

    def do_POST(self):
        svc = self.server.mock_service
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        if path in ("/healthz", "/v1/models"):
            return self._send_error(405, "method_not_allowed", "use GET for this route")
        if path not in ("/v1/chat/completions", "/v1/messages", "/v1/responses"):
            return self._send_error(404, "not_found", "unknown route")
        api = {"/v1/chat/completions": "openai", "/v1/messages": "anthropic",
               "/v1/responses": "responses"}[path]
        query = dict(parse_qsl(parts.query))
        try:
            raw = self._read_body()
        except _MockRefused as err:
            return self._send_error(err.status, err.code, err.message)
        try:
            req = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._send_error(400, "bad_json", "request body is not valid JSON")
        if type(req) is not dict:
            return self._send_error(400, "bad_json", "request body must be a JSON object")
        model = req.get("model")
        if type(model) is not str or not model:
            return self._send_error(400, "invalid_model", "model must be a non-empty string")
        if api == "responses":
            raw_input = req.get("input")
            if type(raw_input) is not list or not raw_input:
                return self._send_error(400, "invalid_input", "input must be a non-empty list")
        else:
            messages = req.get("messages")
            if type(messages) is not list or not messages:
                return self._send_error(400, "invalid_messages", "messages must be a non-empty list")
        stream = req.get("stream", False)
        if type(stream) is not bool:
            return self._send_error(400, "invalid_value", "stream must be a boolean")
        try:
            scenario = self._resolve_scenario(svc, req, query)
        except _MockRefused as err:
            return self._send_error(err.status, err.code, err.message)

        reply = _scenario_reply(scenario, chunk_size=svc.chunk_size,
                                runaway_tokens=svc.runaway_completion_tokens)
        pt = _responses_prompt_tokens(req) if api == "responses" else _prompt_tokens(req)
        ct = _completion_tokens(reply)
        if scenario == "latency":
            time.sleep(svc.latency_s)
        json_builder, sse_builder = {"openai": (_openai_json, _openai_sse),
                                     "responses": (_responses_json, _responses_sse),
                                     "anthropic": (_anthropic_json, _anthropic_sse)}[api]
        if stream:
            return self._send_sse(sse_builder(reply, model, pt, ct), svc.chunk_delay_s)
        return self._send_json(200, json_builder(reply, model, pt, ct))

    def _resolve_scenario(self, svc, req: dict, query: dict) -> str:
        value = self.headers.get("X-Mock-Scenario") or query.get("scenario")
        if value is not None:
            if value not in SCENARIOS:
                raise _MockRefused(400, "unknown_scenario",
                                   f"scenario must be one of: {', '.join(SCENARIOS)}")
            return value
        model = req.get("model")
        if type(model) is str and model in SCENARIOS:
            return model
        return svc.scenario

    def _read_body(self) -> bytes:
        if self.headers.get("Transfer-Encoding"):
            raise _MockRefused(400, "transfer_encoding_not_allowed",
                               "Transfer-Encoding is not accepted")
        raw_cl = self.headers.get("Content-Length")
        if (raw_cl is None or len(self.headers.get_all("Content-Length") or []) > 1
                or not CONTENT_LENGTH_RX.fullmatch(raw_cl.strip())):
            raise _MockRefused(400, "invalid_content_length", "invalid Content-Length header")
        length = int(raw_cl.strip())
        if length > MAX_BODY_BYTES:
            raise _MockRefused(413, "request_too_large",
                               f"request body over {MAX_BODY_BYTES} bytes")
        data = self.rfile.read(length) if length else b""
        if len(data) != length:
            raise _MockRefused(400, "truncated_body",
                               "request body shorter than Content-Length")
        return data


class MockLLMServer:
    """Embeddable deterministic mock LLM instance (zero module-global state)."""

    def __init__(
        self,
        *,
        scenario: str = "benign",
        model: str = DEFAULT_MODEL,
        chunk_delay_s: float = 0.0,
        latency_s: float = DEFAULT_LATENCY_S,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        runaway_completion_tokens: int = DEFAULT_RUNAWAY_TOKENS,
    ):
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}; choose from: {', '.join(SCENARIOS)}")
        chunk_delay = _checked_number(chunk_delay_s, "chunk_delay_s")
        latency = _checked_number(latency_s, "latency_s")
        chunk_size_f = _checked_number(chunk_size, "chunk_size")
        runaway_f = _checked_number(runaway_completion_tokens,
                                    "runaway_completion_tokens")
        if chunk_delay < 0 or latency < 0:
            raise ValueError("chunk_delay_s and latency_s must be >= 0")
        if chunk_size_f < 1:
            raise ValueError("chunk_size must be >= 1")
        if runaway_f < 1:
            raise ValueError("runaway_completion_tokens must be >= 1")
        self.scenario = scenario
        self.model = model
        self.chunk_delay_s = chunk_delay
        self.latency_s = latency
        self.chunk_size = int(chunk_size_f)
        self.runaway_completion_tokens = int(runaway_f)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self, host: str = "127.0.0.1", port: int = 0) -> tuple[str, int]:
        if self._server is not None:
            raise ValueError("mock LLM server is already started")
        self._server = _QuietThreadingHTTPServer((host, port), _MockHandler)
        self._server.mock_service = self
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()
        return self._server.server_address

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m mockllm.mock_llm",
        description="Deterministic scripted mock LLM backend (M1.4a; M1.5 & M3.2)")
    parser.add_argument("--scenario", choices=SCENARIOS, default="benign",
                        help="default scenario for requests without an explicit flag")
    parser.add_argument("--listen", default=os.environ.get("MOCK_LLM_LISTEN", "127.0.0.1:8099"),
                        help="listen address host:port (default: 127.0.0.1:8099)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--chunk-delay-s", type=float, default=0.0,
                        help="delay between SSE content chunks (streaming scenario)")
    parser.add_argument("--latency-s", type=float, default=DEFAULT_LATENCY_S,
                        help="pre-response delay for the latency scenario")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
                        help="SSE content chunk size in characters (streaming scenario)")
    args = parser.parse_args(argv)

    host, port_s = args.listen.rsplit(":", 1)
    svc = MockLLMServer(
        scenario=args.scenario, model=args.model, chunk_delay_s=args.chunk_delay_s,
        latency_s=args.latency_s, chunk_size=args.chunk_size)
    bound_host, bound_port = svc.start(host=host, port=int(port_s))
    print(f"mock-llm v1 serving scenario={args.scenario} on {bound_host}:{bound_port} "
          f"model={args.model}", flush=True)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        svc.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())