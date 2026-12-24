"""Adversarial security tests for the hardened LLM gateway (M1.1 / F04 / F05 / I1,I4,I5,I6)."""
from concurrent.futures import ThreadPoolExecutor
import copy
import http.client
import json
import os
from pathlib import Path
import random
import re
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gateway import server as gw_server
from gateway.server import GatewayService, _UnixHTTPConnection, load_config, publish_unix_server
from gateway.store import SQLiteStore


def _cfg_for(upstream_port: int, *, max_request_bytes: int = 8192, max_inflight: int = 16) -> dict:
    cfg = copy.deepcopy(load_config())
    cfg["upstreams"]["mock"]["base_url"] = f"http://127.0.0.1:{upstream_port}/v1"
    cfg["upstreams"]["anthropic"]["base_url"] = f"http://127.0.0.1:{upstream_port}/v1"
    cfg["limits"]["max_request_bytes"] = max_request_bytes
    cfg["limits"]["max_response_bytes"] = 65536
    cfg["limits"]["max_inflight_per_key"] = max_inflight
    cfg["limits"]["max_tokens_cap"] = 1024
    cfg["limits"]["default_max_tokens"] = 128
    cfg["limits"]["upstream_timeout_s"] = 5
    return cfg


class _ControllableUpstream:
    """In-process upstream supporting JSON, SSE, slow blocking calls, and mid-stream pauses."""

    def __init__(self):
        self.count = 0
        self.bodies: list[bytes] = []
        self._lock = threading.Lock()
        self.delay_event: threading.Event | None = None
        self.entered_event: threading.Event | None = None
        self.stream_chunk1_sent: threading.Event | None = None
        self.stream_release_chunk2: threading.Event | None = None
        self.stream_omit_done: bool = False
        self.responses_omit_usage: bool = False
        self.messages_cut: bool = False
        self.usage_override: dict | None = None
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b""
                with parent._lock:
                    parent.count += 1
                    parent.bodies.append(raw)
                body = json.loads(raw.decode("utf-8"))
                if parent.entered_event is not None:
                    parent.entered_event.set()
                if parent.delay_event is not None:
                    parent.delay_event.wait(timeout=5.0)
                if self.path.rstrip("/").endswith("/responses"):
                    return self._responses_reply(body)
                if self.path.rstrip("/").endswith("/messages"):
                    return self._messages_reply(body)
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    c1 = b'data: {"choices":[{"index":0,"delta":{"content":"SECRET_SSE_CHUNK_1"}}]}\n\n'
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(c1), c1))
                    self.wfile.flush()
                    if parent.stream_chunk1_sent is not None:
                        parent.stream_chunk1_sent.set()
                    if parent.stream_release_chunk2 is not None:
                        parent.stream_release_chunk2.wait(timeout=5.0)
                    c2 = b'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5}}\n\ndata: [DONE]\n\n'
                    try:
                        if not parent.stream_omit_done:
                            self.wfile.write(b"%x\r\n%s\r\n" % (len(c2), c2))
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    except OSError:
                        pass
                else:
                    usage = parent.usage_override or {"prompt_tokens": 10, "completion_tokens": 5}
                    payload = json.dumps({
                        "id": "cmpl_adv",
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": "SECRET_ANSWER"}}],
                        "usage": usage,
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    try:
                        self.wfile.write(payload)
                    except OSError:
                        pass

            def _responses_reply(self, body):
                """OpenAI Responses frames for the M3.6 route, with complete usage unless disabled."""
                response = {"id": "resp_mock", "object": "response", "created": 1700000000,
                            "model": body.get("model", "mock"), "status": "completed",
                            "output": [{"type": "message", "id": "msg_resp", "role": "assistant",
                                        "content": [{"type": "output_text", "text": "SECRET_ANSWER"}]},
                                       {"type": "function_call", "id": "fc_resp", "call_id": "call_1",
                                        "name": "shell", "arguments": "{}"}]}
                if not parent.responses_omit_usage:
                    response["usage"] = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                                         "input_tokens_details": {"cached_tokens": 0},
                                         "output_tokens_details": {"reasoning_tokens": 0}}
                if body.get("stream"):
                    frame = (b'event: response.output_item.added\ndata: ' + json.dumps({
                        "type": "response.output_item.added", "output_index": 1,
                        "item": response["output"][1]}).encode("utf-8") + b'\n\n'
                        + b'event: response.completed\ndata: ' + json.dumps(
                            {"type": "response.completed", "response": response}).encode("utf-8") + b'\n\n')
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    try:
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(frame), frame))
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    except OSError:
                        pass
                    return
                payload = json.dumps(response).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                try:
                    self.wfile.write(payload)
                except OSError:
                    pass

            def _messages_reply(self, body):
                """Radiance 2.5.0 on /v1/messages: message_start counts the whole prompt as input_tokens, the
                final event and the JSON body only the part that was not cached."""
                usage = {"input_tokens": 100, "cache_creation_input_tokens": 0,
                         "cache_read_input_tokens": 900, "output_tokens": 50}
                block = {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}}
                start = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                         "content": [], "stop_reason": None, "stop_sequence": None}
                if body.get("stream"):
                    events = [
                        {"type": "message_start", "message": dict(start, usage={"input_tokens": 1000, "output_tokens": 0})},
                        {"type": "content_block_start", "index": 0, "content_block": block},
                        {"type": "content_block_delta", "index": 0,
                         "delta": {"type": "input_json_delta", "partial_json": '{"command": "ls"}'}},
                        {"type": "content_block_stop", "index": 0}]
                    if not parent.messages_cut:
                        events += [{"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                                    "usage": usage}, {"type": "message_stop"}]
                    ctype = "text/event-stream"
                    payload = b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events)
                else:
                    ctype = "application/json"
                    payload = json.dumps(dict(start, content=[dict(block, input={"command": "ls"})],
                                              stop_reason="tool_use", usage=usage)).encode()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        class QuietServer(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass

        self._server = QuietServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()

    def close(self):
        if self.delay_event is not None:
            self.delay_event.set()
        if self.stream_release_chunk2 is not None:
            self.stream_release_chunk2.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)


class _MockBarrierCollector:
    """Unix-socket collector matching observe.collector /barrier?sandbox_id=...&t=<int_ns>."""

    def __init__(self, sock_path: str):
        self.sock_path = sock_path
        self.requests: list[dict] = []
        self.responses: list[tuple[int, dict]] = []
        self.default_response: tuple[int, dict] = (200, {"ready": True, "quarantined": False, "gap": False})
        self._lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                q = dict(urllib.parse.parse_qsl(parsed.query))
                with parent._lock:
                    parent.requests.append({"path": parsed.path, "query": q})
                    status, body = parent.responses.pop(0) if parent.responses else parent.default_response
                raw = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self._server = publish_unix_server(sock_path, Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)


def _post_raw(host: str, port: int, path: str, headers: dict, raw_body: bytes) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5.0)
    try:
        conn.request("POST", path, body=raw_body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _send_raw_http(host: str, port: int, payload: bytes) -> bytes:
    with socket.create_connection((host, port), timeout=5.0) as sock:
        sock.sendall(payload)
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            part = sock.recv(4096)
            if not part:
                break
            chunks.append(part)
        return b"".join(chunks)


class ChatValidationOrderTests(unittest.TestCase):
    def test_first_refusal_preserves_code_and_field_path(self):
        messages = [{"role": "user", "content": "x"},
                    {"role": "assistant", "tool_calls": [{"index": True, "type": "other"}]}]
        request = {"messages": messages, "tools": [None], "temperature": -1}
        cases = (
            ({"max_tokens": None, "max_completion_tokens": 1}, "conflicting_max_tokens",
             "specify at most one of max_tokens or max_completion_tokens"),
            ({"max_tokens": None}, "invalid_max_tokens", "max_tokens must not be null"),
            ({"stream_options": {"include_usage": 1}}, "invalid_value", "stream_options.include_usage must be a boolean"),
            ({}, "invalid_value", "messages[1].tool_calls[0].index must be a non-negative integer"),
            ({"messages": messages[:1]}, "invalid_value", "tools[0]: must be an object"),
        )
        for overrides, code, message in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(gw_server.Refused) as exc:
                    gw_server.rebuild_openai(request | overrides, load_config()["limits"])
                error = exc.exception
                self.assertEqual((error.status, error.code, error.message), (400, code, message))


_CODEX_UUIDS = ("9f1c0c1e-2a2b-4c3d-8e4f-5a6b7c8d9e0f", "1b2c3d4e-5f60-4a7b-8c9d-0e1f2a3b4c5d",
                "2c3d4e5f-6a7b-8c9d-0e1f-2a3b4c5d6e7f", "3d4e5f6a-7b8c-9d0e-1f2a-3b4c5d6e7f80",
                "4e5f6a7b-8c9d-0e1f-2a3b-4c5d6e7f8091")


def codex_metadata() -> dict:
    """The eight ``client_metadata`` entries a real Codex CLI 0.179 run sent (review C1, round 2).

    Seven are short ids. ``x-codex-turn-metadata`` carries the serialized turn state at
    the 742 bytes the reviewer measured, which the previous 256-character limit refused
    and which blocked the very first request of the run.
    """
    blob = {"turn_id": _CODEX_UUIDS[3], "model_provider": "sandbox", "wire_api": "responses",
            "tools": ["exec_command", "write_stdin", "message_user"],
            "reasoning": {"effort": "low", "summary": "auto"}, "approval_policy": "never",
            "sandbox_mode": "danger-full-access", "trace": ""}
    text = json.dumps(blob)
    blob["trace"] = "t" * (742 - len(text))
    text = json.dumps(blob)
    assert len(text.encode("utf-8")) == 742, "fixture drifted from the size the reviewer measured"
    return {"originator": "codex_cli_rs", "root_turn_id": _CODEX_UUIDS[0], "session_id": _CODEX_UUIDS[1],
            "thread_id": _CODEX_UUIDS[2], "turn_id": _CODEX_UUIDS[3],
            "x-codex-installation-id": _CODEX_UUIDS[4],
            "x-codex-window-id": "codex-window-0123456789abcdef012345678",
            "x-codex-turn-metadata": text}


class _RouteTestCase(unittest.TestCase):
    """One gateway with a ready barrier, a synthetic key and a controllable upstream."""
    route = sandbox = ""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.upstream = _ControllableUpstream()
        self.addCleanup(self.upstream.close)
        self.store = SQLiteStore(os.path.join(self.tmp.name, "route.db"))
        self.addCleanup(self.store.close)
        self.svc = GatewayService(config=_cfg_for(self.upstream.port), store=self.store, replica="gw-route")
        self.host, self.port = self.svc.start(host="127.0.0.1", port=0, poll_interval=0.01)
        self.addCleanup(self.svc.stop)
        self.key = self.store.issue_key(
            sandbox_id=self.sandbox, task_id="task-route", data_class="synthetic",
            budget_tokens=20000, models=["coder"], rpm=200,
        )
        sock = os.path.join(self.tmp.name, f"ready-{time.monotonic_ns()}.sock")
        self.barrier = _MockBarrierCollector(sock)
        self.addCleanup(self.barrier.close)
        self.svc.barrier_socket = sock

    def _post(self, body, route=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        return _post_raw(self.host, self.port, route or self.route,
                         {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}, raw)


class ChangedRequestTests(unittest.TestCase):
    """I5: whatever a client sends, the gateway builds a request that can be sent on or refuses it with a reason. Any
    other exception would end the handler thread without a reply and without an audit event."""
    ODD = ("null", '""', "0", "-1", "9" * 30, "1.5", "true", "[]", "{}", "[[]]", "[{}]", r'"\ud800"', r'"\u0000"', '"system"',
           '"tool_result"', r'{"type": "text", "text": "\udfff"}', '{"type": "document", "source": {}}',
           '{"cache_control": {"type": "ephemeral"}}', "[" * 900 + "]" * 900)  # JSON

    @staticmethod
    def _requests():
        """One conversation with a tool call for each of the three routes."""
        schema = {"type": "object", "properties": {}}
        yield gw_server.rebuild_openai, {"model": "coder", "max_tokens": 64, "stream": True, "messages": [
            {"role": "system", "content": "be brief"}, {"role": "user", "content": [{"type": "text", "text": "go"}]},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "bash", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "ok"}],
            "tools": [{"type": "function", "function": {"name": "bash", "description": "run", "parameters": schema}}]}
        yield gw_server.rebuild_responses, {"model": "coder", "stream": True, "store": False, "instructions": "be brief",
            "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "go"}]},
                      {"type": "function_call", "call_id": "c1", "name": "exec", "arguments": "{}"},
                      {"type": "function_call_output", "call_id": "c1", "output": "ok"}],
            "tools": [{"type": "function", "name": "exec", "description": "run", "parameters": schema}]}
        yield gw_server.rebuild_anthropic, MessagesRouteTests._claude_code(MessagesRouteTests)

    def test_a_changed_request_is_built_or_refused(self):
        def places(node):
            for key, value in node.items() if type(node) is dict else enumerate(node):
                yield node, key
                if type(value) in (dict, list):
                    yield from places(value)
        limits, rng = load_config()["limits"], random.Random(1)
        for rebuild, request in self._requests():
            with self.subTest(route=rebuild.__name__):
                rebuild(copy.deepcopy(request), limits)  # unchanged it is accepted
                built = 0
                for _ in range(1500):
                    changed = copy.deepcopy(request)
                    for box, key in rng.sample(list(places(changed)), rng.choice((1, 1, 2))):
                        if type(box) is dict and rng.random() < .3:
                            key = rng.choice(("extra", "type", "content", "text", "system"))
                        box[key] = json.loads(rng.choice(self.ODD))
                    try:
                        body, _ = rebuild(gw_server.strict_json_loads(json.dumps(changed).encode()), limits)
                    except gw_server.Refused:
                        continue
                    json.dumps(gw_server.scan_and_redact_body(body)[0], ensure_ascii=False).encode("utf-8")
                    built += 1
                self.assertGreater(built, 50)  # otherwise the test only shows that everything is refused


class SplitSecretTests(_RouteTestCase):
    """I1, I6: a request is one text for whoever receives it, so a secret split over two of its messages is still sent."""
    sandbox = "sbx-split"

    @staticmethod
    def _requests(a, b):
        """The same two halves in every place where one text of a request can follow another."""
        def said(role, content):
            return {"role": role, "content": content}

        def result(name, text):
            return {"type": "tool_result", "tool_use_id": name, "content": text}

        def item(text):
            return {"type": "message", **said("user", [{"type": "input_text", "text": text}])}

        def output(name, text):
            return {"type": "function_call_output", "call_id": name, "output": text}
        calls = said("assistant", [{"type": "tool_use", "id": name, "name": "Bash", "input": {}} for name in ("toolu_1", "toolu_2")])
        chat_calls = {"role": "assistant", "content": None, "tool_calls": [
            {"id": name, "type": "function", "function": {"name": "bash", "arguments": "{}"}} for name in ("call_1", "call_2")]}
        go = said("user", "go")
        for name, messages in (
                ("two messages", [go, said("user", a), said("user", b), go]),
                ("system prompt and first message", [said("system", a), said("user", b), go]),
                ("two tool results", [go, chat_calls, {"role": "tool", "tool_call_id": "call_1", "content": a},
                                      {"role": "tool", "tool_call_id": "call_2", "content": b}])):
            yield "chat, " + name, "/v1/chat/completions", {"messages": messages}
        for name, body in (
                ("two items", {"input": [item("go"), item(a), item(b), item("go")]}),
                ("instructions and first item", {"instructions": a, "input": [item(b)]}),
                ("two tool results", {"input": [output("call_1", a), output("call_2", b)]})):
            yield "responses, " + name, "/v1/responses", body
        for name, body in (
                ("two messages", {"messages": [go, said("user", a), said("user", b), go]}),
                ("system prompt and first message", {"system": a, "messages": [said("user", b), go]}),
                ("message and reminder", {"messages": [said("user", a), said("system", b)]}),
                ("two tool results", {"messages": [go, calls, said("user", [result("toolu_1", a), result("toolu_2", b)])]}),
                ("tool result and text", {"messages": [go, calls, said("user", [result("toolu_1", "ok"), result("toolu_2", a), {"type": "text", "text": b}])]}),
                ("text and tool input", {"messages": [go, said("assistant", [{"type": "text", "text": a}, {
                    "type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": b}}]), said("user", [result("toolu_1", "ok")])]})):
            yield "messages, " + name, "/v1/messages", {"max_tokens": 64, **body}

    def test_a_secret_split_over_two_texts_is_refused(self):
        for halves in (("key AKIA", "IOSFODNN7EXAMPLE."), ("AKIA", "IOSFODNN7EXAMPLE"),  # the texts around it can end in a letter
                       ("-----BEGIN RSA", "PRIVATE KEY-----"), ("secret_access_key =", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"),
                       ("some words " * 50 + "AKIA", "IOSFODNN7EXAMPLE" + " and more" * 50)):
            for name, route, body in self._requests(*halves):
                with self.subTest(case=name, half=halves[0]):
                    status, raw = self._post({"model": "coder", **body}, route)
                    self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"), raw)
                    self.assertEqual(len(self.svc.audit_events[-1]["dlp.findings"]), 1)
        self.assertEqual(self.upstream.count, 0)

    def test_a_secret_split_over_more_texts_is_refused(self):
        for pieces in (("key:", "AKIA", "IOSF", "ODNN7", "EXAMPLE", "."), ("go", "-----BEGIN", "RSA", "PRIVATE", "KEY-----", "go")):
            said = [{"role": "user", "content": text} for text in pieces]
            for route in ("/v1/chat/completions", "/v1/messages"):
                with self.subTest(route=route, first=pieces[1]):
                    self.assertEqual(self._post({"model": "coder", "max_tokens": 64, "messages": said}, route)[0], 403)

    def test_a_split_platform_key_is_removed_and_the_rest_is_sent(self):
        for name, route, body in self._requests("env " + self.key[:12], self.key[12:] + " tail"):
            with self.subTest(case=name):
                status, raw = self._post({"model": "coder", **body}, route)
                self.assertEqual(status, 200, raw)
                sent = self.upstream.bodies[-1].decode("utf-8")
                self.assertNotIn(self.key[:12], sent)
                self.assertNotIn(self.key[12:], sent)
                self.assertEqual(sent.count("[REDACTED]"), 2)

    def test_texts_that_only_stand_next_to_each_other_are_no_secret(self):
        """Labels such as the role do not separate two texts. Another text does, and a whole word at each end too."""
        for halves in (("key AKIA.", "IOSFODNN7EXAMPLE"), ("the prefix is sk-sbx-", "short"), ("ASIA", "Total: 12")):
            for name, route, body in self._requests(*halves):
                with self.subTest(case=name, half=halves[0]):
                    status, raw = self._post({"model": "coder", **body}, route)
                    self.assertEqual(status, 200, raw)
                    self.assertNotIn("[REDACTED]", self.upstream.bodies[-1].decode("utf-8"))


class MessagesRouteTests(_RouteTestCase):
    """M3.8 step 1: DLP, accounting and refusals on /v1/messages (docs/results/claude-code-design-2026-12-22.md)."""
    route, sandbox = "/v1/messages", "sbx-msg"

    def _turn(self, *blocks, **fields):
        messages = [{"role": "user", "content": "list the files"}]
        if blocks:
            messages.append({"role": "assistant", "content": list(blocks)})
        return dict({"model": "coder", "max_tokens": 64, "messages": messages}, **fields)

    @staticmethod
    def _thinking(text):
        return {"type": "thinking", "thinking": text, "signature": ""}

    def test_a_secret_split_over_thinking_blocks_is_found(self):
        """I6: the engine joins the thinking blocks of a message without a separator, wherever they stand."""
        first, second = self._thinking("AKIA"), self._thinking("IOSFODNN7EXAMPLE")
        between = {"type": "text", "text": "ok"}
        for label, blocks in (("adjacent", (first, second)), ("apart", (first, between, second))):
            with self.subTest(case=label):
                status, raw = self._post(self._turn(*blocks))
                self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"))
        self.assertEqual(self.upstream.count, 0)

        status, raw = self._post(self._turn(self._thinking(self.key[:12]), between, self._thinking(self.key[12:])))
        self.assertEqual(status, 200, raw)
        sent = self.upstream.bodies[-1].decode("utf-8")
        self.assertNotIn(self.key[:12], sent)
        self.assertNotIn(self.key[12:], sent)
        self.assertIn("ok", sent)  # only the parts that carried the key are redacted

    def test_cached_prompt_tokens_are_charged_and_the_reply_is_described(self):
        """I5: Messages reports cached tokens beside input_tokens. 100 + 900 is the prompt, in JSON and SSE alike."""
        for stream in (False, True):
            with self.subTest(stream=stream):
                status, raw = self._post(self._turn(stream=stream))
                self.assertEqual(status, 200, raw)
                row, event = self.store.list_calls(self.sandbox)[-1], self.svc.audit_events[-1]
                self.assertEqual((row["state"], row["actual"]), ("settled", 1050))
                self.assertEqual({k: event.get(k) for k in (
                    "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.usage.cached_tokens",
                    "gen_ai.response.finish_reasons")}, {
                    "gen_ai.usage.input_tokens": 1000, "gen_ai.usage.output_tokens": 50,
                    "gen_ai.usage.cached_tokens": 900, "gen_ai.response.finish_reasons": ["tool_calls"]})
                self.assertEqual([c["name"] for c in event["tool_calls"]], ["Bash"])

    def test_a_cut_stream_stays_open_at_its_reservation(self):
        """GW-4: message_start alone settles nothing, although it already names the prompt tokens."""
        self.upstream.messages_cut = True
        self.assertEqual(self._post(self._turn(stream=True))[0], 200)
        row, event = self.store.list_calls(self.sandbox)[-1], self.svc.audit_events[-1]
        self.assertEqual((row["state"], event["usage_incomplete"]), ("ambiguous", True))
        self.assertNotIn("gen_ai.response.finish_reasons", event)

    def test_stream_usage_follows_the_last_event(self):
        """The final counts replace the first ones. A malformed final count leaves the call unsettled."""
        def feed(*events):
            sniff = gw_server.StreamSniffer("anthropic")
            for event in events:
                sniff.feed(b"data: " + json.dumps(event).encode("utf-8") + b"\n\n")
            return sniff
        start = {"type": "message_start", "message": {"usage": {
            "input_tokens": 3, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 7, "output_tokens": 1}}}
        stop = {"type": "message_stop"}

        def delta(reason="end_turn", **usage):
            return {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": usage}
        only_output = feed(start, delta(output_tokens=9), stop)  # the shape without input counts in the last event
        self.assertEqual((only_output.complete, only_output.usage, only_output.details),
                         (True, {"in": 15, "out": 9}, {"cached_tokens": 7}))
        replaced = feed(start, delta(input_tokens=2, cache_read_input_tokens=20, output_tokens=9), stop)
        self.assertEqual((replaced.usage, replaced.details), ({"in": 22, "out": 9}, {"cached_tokens": 20}))
        for bad in (-1, True, 1.5, "4"):
            for field in ("input_tokens", "cache_read_input_tokens"):
                usage = dict({"input_tokens": 2, "output_tokens": 9}, **{field: bad})
                self.assertFalse(feed(start, delta(**usage), stop).complete, (field, bad))
        for reason, name in (("end_turn", "stop"), ("stop_sequence", "stop"), ("tool_use", "tool_calls"),
                             ("max_tokens", "length"), ("refusal", "refusal")):
            self.assertEqual(feed(start, delta(reason, output_tokens=1), stop).finish, [name])

    def _claude_code(self, **fields):
        """A second request of Claude Code 2.1.355 as recorded with its switches on (reviews/claude-code)."""
        return dict({"model": "coder", "max_tokens": 64, "stream": True, "thinking": {"type": "adaptive"},
                     "metadata": {"user_id": '{"device_id":"d3v1ce","account_uuid":"","session_id":"s3ss10n"}'},
                     "system": [{"type": "text", "text": "You are an agent."}],
                     "messages": [
                         {"role": "user", "content": [{"type": "text", "text": "fix it"}]},
                         {"role": "system", "content": "The date is today."},
                         {"role": "assistant", "content": [
                             self._thinking("look first"),
                             {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "ls"}}]},
                         {"role": "user", "content": [
                             {"type": "tool_result", "tool_use_id": "toolu_1", "content": "a.py", "is_error": False}]}],
                     "tools": [{"name": "Bash", "description": "run", "input_schema": {"type": "object"}}]}, **fields)

    def test_the_recorded_claude_code_request_passes_without_its_identifiers(self):
        """M3.8 step 3: the client's own IDs stay out of the forwarded body and the audit log."""
        request = self._claude_code()
        status, raw = self._post(request, "/v1/messages?beta=true")
        self.assertEqual(status, 200, raw)
        sent = json.loads(self.upstream.bodies[-1])
        self.assertNotIn("metadata", sent)
        self.assertEqual({k: sent[k] for k in ("messages", "system", "thinking", "tools")},
                         {k: request[k] for k in ("messages", "system", "thinking", "tools")})
        for leak in ("d3v1ce", "s3ss10n"):
            self.assertNotIn(leak, json.dumps(sent) + json.dumps(list(self.svc.audit_events)))

    def test_only_the_recorded_additions_are_accepted(self):
        """The three additions stay as narrow as the recording. Everything beside them is still refused."""
        for route in ("/v1/messages?beta=false", "/v1/messages?beta=true&x=1", "/v1/messages?x=1&beta=true",
                      "/v1/messages?", "/v1/messages/count_tokens?beta=true", "/v1/chat/completions?beta=true",
                      "/v1/responses?beta=true"):
            with self.subTest(route=route):
                self.assertEqual(self._post(self._claude_code(), route)[0], 404)

        def reminder(content, **fields):
            return {"messages": [{"role": "user", "content": "hi"}, dict({"role": "system", "content": content}, **fields)]}
        text = [{"type": "text", "text": "note"}]
        for change in (
                {"metadata": {"user_id": "x" * 513}}, {"metadata": {"user_id": 7}}, {"metadata": {}},
                {"metadata": {"user_id": "a", "task": "b"}}, {"metadata": "a"}, {"metadata": None},
                {"thinking": {"type": "adaptive", "budget_tokens": 9}}, {"thinking": {"type": "adaptive", "display": "omitted"}},
                {"thinking": {"type": "between_tools"}}, {"output_config": {"effort": "high"}}, {"context_management": {}},
                reminder(""), reminder([]), reminder(None), reminder([self._thinking("note")]),
                reminder([{"type": "tool_result", "tool_use_id": "t", "content": "note"}]),
                reminder([dict(text[0], cache_control={"type": "ephemeral"})]),
                reminder(text, output_config={"effort": "max"}), reminder(text, clear_at="next_user_message"),
                {"messages": [{"role": "developer", "content": "note"}]}):
            with self.subTest(change=change):
                self.assertEqual(self._post(self._claude_code(**change))[0], 400)
        self.assertEqual(self.upstream.count, 0)

    def test_secrets_in_system_reminders_are_found(self):
        """I6 covers the reminders the client writes between turns, whole or split over text parts."""
        for content in ("key AKIAIOSFODNN7EXAMPLE", [{"type": "text", "text": "AKIA"}, {"type": "text", "text": "IOSFODNN7EXAMPLE"}]):
            with self.subTest(content=content):
                request = self._claude_code()
                request["messages"][1]["content"] = content
                status, raw = self._post(request)
                self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"))
        self.assertEqual(self.upstream.count, 0)

    def test_lab_messages_use_the_private_socket_and_never_the_cloud_route(self):
        """ADR-0008: on the lab route Messages changes the protocol, not the destination or the credentials."""
        seen = []

        class Relay(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                seen.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                reply = json.dumps({"type": "message", "role": "assistant", "content": [{"type": "text", "text": "ok"}],
                                    "stop_reason": "end_turn", "usage": {"input_tokens": 3, "output_tokens": 1}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        path = os.path.join(self.tmp.name, "model.sock")
        relay = publish_unix_server(path, Relay)
        self.addCleanup(relay.server_close)
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        self.addCleanup(relay.shutdown)
        self.svc.config["upstreams"]["local"] = {"provider": "local-openai", "pi_socket": path,
                                                 "base_url": f"http://127.0.0.1:{self.upstream.port}/v1"}
        self.key = self.store.issue_key(sandbox_id="sbx-lab", task_id="task-lab", data_class="internal",
                                        budget_tokens=20000, models=["coder"], rpm=200)
        self.assertEqual(self._post(self._claude_code(stream=False), "/v1/messages?beta=true")[0], 200)
        (route, headers, _), = seen
        self.assertEqual((route, headers["X-Task-ID"]), ("/v1/messages", "task-lab"))
        self.assertFalse({"authorization", "x-api-key", "anthropic-beta"} & {name.lower() for name in headers})

        # A credential on the socket route, or the socket on any other route, stops before the socket.
        self.svc.config["upstreams"]["local"]["api_key_env"] = "LAB_TEST_KEY"
        with patch.dict(os.environ, {"LAB_TEST_KEY": "never-sent"}):
            self.assertEqual(self._post(self._claude_code())[0], 503)
        self.svc.config["upstreams"]["anthropic"]["pi_socket"] = path
        self.key = self.store.issue_key(sandbox_id="sbx-cloud", task_id="task-cloud", data_class="cloud",
                                        budget_tokens=20000, models=["coder"], rpm=200)
        self.assertEqual(self._post(self._claude_code())[0], 503)
        self.assertEqual((len(seen), self.upstream.count), (1, 0))

    def test_half_a_character_is_refused_with_a_record_on_every_route(self):
        """A client that cuts a text inside an emoji sends an unpaired surrogate. It ended the handler thread: no reply
        and no audit event."""
        def body(route, text, model="coder"):
            content = [{"type": "input_text", "text": text}] if route == "/v1/responses" else text
            message = {"role": "user", "content": content}
            return {"model": model, "input": [{"type": "message", **message}]} if route == "/v1/responses" else {
                "model": model, "max_tokens": 64, "messages": [message]}
        for route in ("/v1/chat/completions", "/v1/responses", "/v1/messages"):
            for request in (body(route, "cut \ud83d"), body(route, "\ude00 cut"), body(route, "ok", model="coder\ud83d")):
                with self.subTest(route=route, request=str(request).encode("ascii", "backslashreplace")):
                    before = self.upstream.count
                    status, raw = self._post(request, route)
                    self.assertEqual((status, json.loads(raw)["error"]["type"], self.upstream.count), (400, "bad_json", before))
                    self.assertEqual(self.svc.audit_events[-1]["deny_reason"], "bad_json")
            status, raw = self._post(body(route, "whole \U0001f600"), route)
            self.assertEqual(status, 200, raw)
            self.assertIn("whole \U0001f600", self.upstream.bodies[-1].decode("utf-8"))

    def test_half_a_character_in_a_reply_does_not_cost_the_record(self):
        record, = gw_server.describe_calls([("Bash", '{"command": "curl \ud83d"}')])
        self.assertEqual((record["intent"], record["args_bytes"]), (["network_tool"], 23))

    def test_deeply_nested_json_is_refused_with_a_record_on_every_route(self):
        """A body that is nested too deep used to end the handler thread: no reply and no audit event."""
        def nested(levels):
            return json.loads('{"a":' * levels + "1" + "}" * levels)
        limit = gw_server.MAX_JSON_DEPTH
        self.assertEqual(gw_server.strict_json_loads(json.dumps(nested(limit)).encode()), nested(limit))
        with self.assertRaises(gw_server.Refused):
            gw_server.strict_json_loads(json.dumps(nested(limit + 1)).encode())
        text = [{"role": "user", "content": "hi"}]
        routes = {
            "/v1/chat/completions": lambda schema: {"model": "coder", "messages": text, "tools": [
                {"type": "function", "function": {"name": "t", "parameters": schema}}]},
            "/v1/responses": lambda schema: {"model": "coder", "input": [
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]}],
                "tools": [{"type": "function", "name": "t", "parameters": schema}]},
            "/v1/messages": lambda schema: {"model": "coder", "messages": text, "tools": [
                {"name": "t", "input_schema": schema}]},
        }
        for route, build in routes.items():
            with self.subTest(route=route):
                before = self.upstream.count
                status, raw = self._post(build(nested(900)), route)
                self.assertEqual((status, json.loads(raw)["error"]["type"]), (400, "json_too_deep"))
                event = self.svc.audit_events[-1]
                self.assertEqual((event["decision"], event["deny_reason"], event["sandbox_id"]),
                                 ("deny", "json_too_deep", self.sandbox))
                self.assertEqual(self.upstream.count, before)
                self.assertEqual(self._post(build(nested(40)), route)[0], 200)  # ordinary schemas still pass


class ResponsesRouteTests(_RouteTestCase):
    """M3.6: the stateless /v1/responses subset Codex CLI 0.179 sends."""
    route, sandbox = "/v1/responses", "sbx-resp"

    def test_codex_shape_rebuilds_strictly_and_settles(self):
        """The gateway pins max_output_tokens, keeps store:false and a replayed tool exchange."""
        status, raw = self._post({
            "model": "coder", "instructions": "be brief", "stream": False, "store": False,
            "tools": [{"type": "function", "name": "shell", "description": "run a command",
                       "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}}],
            "tool_choice": "auto", "parallel_tool_calls": False,
            "reasoning": {"effort": "medium", "summary": "auto"}, "include": [],
            "previous_response_id": None,
            "input": [
                {"type": "message", "role": "user",
                 "content": [{"type": "input_text", "text": "print 7"}]},
                {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaque"},
                {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "shell",
                 "arguments": '{"command":"echo 7"}', "status": "completed"},
                {"type": "function_call_output", "call_id": "call_1", "output": "7\n"},
            ],
        })
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.upstream.count, 1)
        sent = json.loads(self.upstream.bodies[0])
        self.assertTrue(sent["model"].startswith("mock-"))  # the alias resolved, never the virtual key
        self.assertEqual(sent["max_output_tokens"], self.svc.limits["default_max_tokens"])
        self.assertIs(sent["store"], False)  # a stateful store:true is refused, false is kept
        self.assertNotIn("previous_response_id", sent)
        self.assertEqual(sent["reasoning"], {"effort": "medium", "summary": "auto"})
        self.assertEqual(sent["tool_choice"], "auto")
        self.assertIs(sent["parallel_tool_calls"], False)
        self.assertEqual(sent["instructions"], "be brief")
        self.assertEqual(sent["input"][1],
                         {"type": "reasoning", "summary": [], "encrypted_content": "opaque"})  # id dropped (C1)
        self.assertEqual(sent["input"][2]["call_id"], "call_1")
        self.assertEqual(sent["input"][3]["output"], "7\n")
        self.assertEqual(sent["tools"][0]["name"], "shell")
        row = self.svc.store.list_calls("sbx-resp")[-1]
        self.assertEqual((row["state"], row["actual"]), ("settled", 15))

    def test_observed_codex_0179_request_rebuilds_and_settles(self):
        """C1: the field names a real Codex CLI 0.179 run put on the wire.

        Captured by a profiler at the gateway during the review VM run: eleven
        top-level fields, four message items carrying ids, and seven tools of two
        shapes. The first version of this route refused the request outright on
        ``client_metadata``, before the evidence barrier and before any dispatch.
        """
        def message(role, text, mid):
            return {"type": "message", "id": mid, "role": role, "status": "completed",
                    "content": [{"type": "input_text" if role == "user" else "output_text", "text": text,
                                 "annotations": [], "logprobs": []}]}

        def function(name):
            return {"type": "function", "name": name, "description": f"{name} tool", "strict": False,
                    "parameters": {"type": "object", "properties": {}}}

        status, raw = self._post({
            "model": "coder", "stream": False, "store": False, "include": [],
            "tool_choice": "auto", "parallel_tool_calls": True,
            "reasoning": {"effort": "low", "summary": "auto"},
            "prompt_cache_key": "bmk-s1", "client_metadata": codex_metadata(),
            "input": [message("user", "print 7", "msg_1"), message("assistant", "done", "msg_2"),
                      message("user", "again", "msg_3"), message("user", "third", "msg_4")],
            "tools": [function("exec_command"), function("write_stdin"), function("message_user"),
                      function("list_agent_models"),
                      {"type": "namespace", "name": "multi_agent_v1",
                       "description": "Tools in the multi_agent_v1 namespace.",
                       "tools": [function("spawn_agent"), function("wait_agent")]},
                      {"type": "namespace", "name": "goals", "description": "",
                       "tools": [function("create_goal"), function("update_goal")]}],
        })
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.upstream.count, 1)
        sent = json.loads(self.upstream.bodies[0])
        self.assertNotIn("client_metadata", sent)   # validated, then dropped (client telemetry)
        self.assertNotIn("prompt_cache_key", sent)  # a provider routing hint, never forwarded
        self.assertEqual([item.get("id") for item in sent["input"]], [None] * 4)
        self.assertTrue(all("status" not in item for item in sent["input"]))
        # annotations/logprobs are not model input and are dropped from the parts.
        self.assertEqual(sent["input"][0]["content"], [{"type": "input_text", "text": "print 7"}])
        self.assertEqual([t["name"] for t in sent["tools"] if t["type"] == "function"],
                         ["exec_command", "write_stdin", "message_user", "list_agent_models"])
        grouped = [t for t in sent["tools"] if t["type"] == "namespace"]
        self.assertEqual([t["name"] for t in grouped], ["multi_agent_v1", "goals"])
        self.assertEqual([i["name"] for i in grouped[0]["tools"]], ["spawn_agent", "wait_agent"])
        self.assertEqual(sent["max_output_tokens"], self.svc.limits["default_max_tokens"])
        self.assertEqual(self.svc.store.list_calls("sbx-resp")[-1]["state"], "settled")

    def test_second_turn_replay_of_server_emitted_items_is_accepted(self):
        """C1: the local server's own replay shapes survive the strict rebuild.

        It emits reasoning items with ``content``, assistant text parts with
        ``annotations``/``logprobs`` and namespaced calls; a client replays all
        three verbatim on the next turn.
        """
        status, raw = self._post({
            "model": "coder", "stream": False, "store": False,
            "tools": [{"type": "namespace", "name": "collab", "description": "",
                       "tools": [{"type": "function", "name": "message_user", "description": "",
                                  "strict": False, "parameters": {}}]}],
            "input": [
                {"type": "message", "role": "user", "id": "msg_u", "status": "completed",
                 "content": [{"type": "input_text", "text": "go"}]},
                {"type": "reasoning", "id": "rs_1", "status": "completed", "summary": [],
                 "content": [{"type": "reasoning_text", "text": "thinking"}]},
                {"type": "message", "role": "assistant", "id": "msg_a", "status": "completed",
                 "content": [{"type": "output_text", "text": "calling", "annotations": [], "logprobs": []}]},
                {"type": "function_call", "id": "fc_1", "call_id": "call_1", "namespace": "collab",
                 "name": "message_user", "arguments": "{}", "status": "completed"},
                {"type": "function_call_output", "id": "fco_1", "call_id": "call_1", "name": "message_user",
                 "namespace": "collab", "status": "completed", "output": "ok"},
            ],
        })
        self.assertEqual(status, 200, raw)
        sent = json.loads(self.upstream.bodies[0])
        self.assertEqual(sent["input"][1]["content"], [{"type": "reasoning_text", "text": "thinking"}])
        self.assertEqual(sent["input"][2]["content"], [{"type": "output_text", "text": "calling"}])
        self.assertEqual(sent["input"][3], {"type": "function_call", "call_id": "call_1",
                                            "name": "message_user", "arguments": "{}", "namespace": "collab"})
        self.assertEqual(sent["input"][4], {"type": "function_call_output", "call_id": "call_1", "output": "ok"})

    def test_responses_route_uses_the_profile_ceiling_when_the_client_sends_none(self):
        """C3: Codex 0.179 has no per-call output-token field, so the profile
        ceiling applies before anything is reserved. The cap still clamps it."""
        limits = dict(copy.deepcopy(self.svc.config["limits"]), responses_default_max_tokens=4096)
        base = {"model": "coder", "stream": False, "store": False,
                "input": [{"type": "message", "role": "user",
                           "content": [{"type": "input_text", "text": "hi"}]}]}
        _body, capped = gw_server.rebuild_responses(base, limits)
        self.assertEqual(capped, limits["max_tokens_cap"])  # 4,096 clamped to the 1,024 cap
        _body, explicit = gw_server.rebuild_responses(dict(base, max_output_tokens=64), limits)
        self.assertEqual(explicit, 64)  # an explicit limit is validated, never overridden
        _body, fallback = gw_server.rebuild_responses(base, self.svc.config["limits"])
        self.assertEqual(fallback, self.svc.config["limits"]["default_max_tokens"])  # Chat default

    def test_observed_client_metadata_is_accepted_and_dropped(self):
        """C1 round 2: the eight entries a real run sends reach the upstream and are dropped.

        The first correction bounded every value at 256 characters, which passed a
        synthetic one-key fixture and still refused the real request.
        """
        base = {"model": "coder", "input": [{"type": "message", "role": "user",
                                             "content": [{"type": "input_text", "text": "hi"}]}]}
        status, raw = self._post(dict(base, client_metadata=codex_metadata()))
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.upstream.count, 1)
        self.assertNotIn("client_metadata", json.loads(self.upstream.bodies[-1]))
        # Id-shaped entries keep the old limit; only the serialized turn blob is wider.
        for value, expected in (("o" * 256, 200), ("o" * 257, 400)):
            with self.subTest(value=len(value)):
                self.assertEqual(self._post(dict(base, client_metadata={"originator": value}))[0], expected)

    def test_turn_metadata_allowance_is_bounded_in_bytes(self):
        """The byte allowance itself, checked where the 8 KiB test body cap is not in the way."""
        limits = self.svc.config["limits"]
        req = {"model": "coder", "input": [{"type": "message", "role": "user",
                                            "content": [{"type": "input_text", "text": "hi"}]}]}
        allowance = gw_server._RESPONSES_TURN_METADATA_MAX
        rebuilt, _cap = gw_server.rebuild_responses(
            dict(req, client_metadata={"x-codex-turn-metadata": "t" * allowance}), limits)
        self.assertNotIn("client_metadata", rebuilt)  # allowed, and still never forwarded
        for value in ("t" * (allowance + 1), "é" * ((allowance // 2) + 1)):  # bytes, not characters
            with self.subTest(bytes=len(value.encode("utf-8"))):
                with self.assertRaises(gw_server.Refused) as caught:
                    gw_server.rebuild_responses(dict(req, client_metadata={"x-codex-turn-metadata": value}), limits)
                self.assertEqual((caught.exception.status, caught.exception.code), (400, "invalid_value"))
        with self.assertRaises(gw_server.Refused):  # a wide blob does not widen an id entry
            gw_server.rebuild_responses(dict(req, client_metadata={"root_turn_id": "o" * 257}), limits)

    def test_guest_json_audit_records_the_derived_finish_reason(self):
        """C4-R: the buffered JSON path used to omit the finish reasons the SSE path derives."""
        status, raw = self._post({"model": "coder", "stream": False, "store": False,
                                  "input": [{"type": "message", "role": "user",
                                             "content": [{"type": "input_text", "text": "run it"}]}]})
        self.assertEqual(status, 200, raw)
        # The upstream reply ends on a function_call, which the engine counts as tool_calls.
        self.assertEqual(self.svc.audit_events[-1]["gen_ai.response.finish_reasons"], ["tool_calls"])

    def test_nested_namespace_custom_and_provider_tools_still_refused(self):
        base = {"model": "coder", "input": [{"type": "message", "role": "user",
                                             "content": [{"type": "input_text", "text": "hi"}]}]}
        for extra in (
            {"tools": [{"type": "namespace", "name": "a", "tools": [
                {"type": "namespace", "name": "b", "tools": [{"type": "function", "name": "f"}]}]}]},
            {"tools": [{"type": "namespace", "name": "a", "tools": [{"type": "custom", "name": "f"}]}]},
            {"tools": [{"type": "namespace", "name": "a"}]},
            {"tools": [{"type": "function", "name": "f", "defer_loading": "yes"}]},
            {"tools": [{"type": "web_search"}]},
            {"client_metadata": {"originator": 1}},
            {"client_metadata": {f"k{i}": "v" for i in range(17)}},
            {"input": [{"type": "message", "role": "user", "id": "x" * 200,
                        "content": [{"type": "input_text", "text": "hi"}]}]},
            {"input": [{"type": "message", "role": "user",
                        "content": [{"type": "output_text", "text": "hi", "logprobs": {}}]}]},
            {"input": [{"type": "reasoning", "content": [{"type": "summary_text", "text": "x"}]}]},
        ):
            with self.subTest(extra=sorted(extra)):
                status, raw = self._post(dict(base, **extra))
                self.assertEqual(status, 400, raw)
        self.assertEqual(self.upstream.count, 0)  # nothing reached the upstream

    def test_stateful_provider_tools_and_unknown_fields_refused(self):
        base = {"model": "coder", "input": [{"type": "message", "role": "user",
                                             "content": [{"type": "input_text", "text": "hi"}]}]}
        for extra in (
            {"previous_response_id": "resp_1"},          # stateful continuation
            {"tools": [{"type": "web_search"}]},         # provider-side tool (I5)
            {"max_output_tokens": True},
            {"max_output_tokens": 0},
            {"max_output_tokens": None},
            {"max_output_tokens": 1025},                 # above the cap
            {"mystery": 1},
            {"stream": "yes"},
            {"store": True},
            {"text": {"verbosity": "max"}},
            {"service_tier": "gold"},
            {"reasoning": {"effort": ".ultra"}},
            {"include": ["response.reasoning_summary_text.delta"]},
        ):
            with self.subTest(extra=extra):
                status, raw = self._post(dict(base, **extra))
                self.assertEqual(status, 400, raw)
                self.assertIn("error", json.loads(raw))
        self.assertEqual(self.upstream.count, 0)  # nothing reached the upstream
    def test_non_text_content_and_unknown_input_items_refused(self):
        base = {"model": "coder"}
        for item in (
            {"type": "input_file", "file_id": "f1"},
            {"type": "message", "role": "user", "content": [{"type": "input_image", "file_id": "f1"}]},
            {"type": "message", "role": "user", "content": "plain string"},
            {"type": "message", "role": "tool", "content": [{"type": "input_text", "text": "x"}]},
            {"type": "item_reference", "id": "msg_1"},
            {"type": "custom_tool_call", "call_id": "c1", "name": "x", "input": "y"},
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "x", "url": "u"}]},
        ):
            with self.subTest(item=item["type"]):
                self.assertEqual(self._post(dict(base, input=[item]))[0], 400)
        for bad_input in ([], {}, "text"):
            with self.subTest(input=bad_input):
                self.assertEqual(self._post(dict(base, input=bad_input))[0], 400)
        self.assertEqual(self.upstream.count, 0)

    def test_the_short_form_of_a_message_is_written_out_and_checked_like_any_other(self):
        """ADR-0014: Grok Build sends messages without a type, and its system prompt as one text."""
        text = [{"type": "input_text", "text": "go"}]
        status, raw = self._post({"model": "coder", "input": [
            {"role": "system", "content": "rules"}, {"role": "user", "content": text}, {"role": "assistant", "content": "done"}]})
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(self.upstream.bodies[0])["input"], [
            {"type": "message", "role": "system", "content": [{"type": "input_text", "text": "rules"}]},
            {"type": "message", "role": "user", "content": text},
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "done"}]}])
        for item in ({"content": "x"}, {"role": "tool", "content": "x"}, {"role": ["user"], "content": "x"}, {"role": "user"},
                     {"role": "user", "content": None}, {"role": "user", "content": "x", "url": "u"}, {"role": "user", "content": "x", "call_id": "c"},
                     {"role": "user", "content": [{"type": "input_image", "file_id": "f"}]}, {"type": "", "role": "user", "content": "x"},
                     {"type": "input_file", "role": "user", "content": "x"}):
            with self.subTest(refused=item):
                self.assertEqual(self._post({"model": "coder", "input": [item]})[0], 400)
        for items in ([{"role": "user", "content": "AKIAIOSFODNN7EXAMPLE"}],
                      [{"role": "user", "content": "AKIA"}, {"role": "assistant", "content": "IOSFODNN7EXAMPLE"}],
                      [{"role": "user", "content": "AKIA"}, {"type": "reasoning", "content": [{"type": "reasoning_text", "text": "hm"}]},
                       {"role": "user", "content": "IOSFODNN7EXAMPLE"}]):
            with self.subTest(blocked=items):
                status, raw = self._post({"model": "coder", "input": items})
                self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"))
        self.assertEqual(self.upstream.count, 1)
        self.assertEqual(self._post({"model": "coder", "input": [{"role": "system", "content": f"key {self.key}"}]})[0], 200)
        self.assertNotIn(self.key.encode(), self.upstream.bodies[1])

    def test_a_tool_description_ends_at_16384_characters(self):
        """ADR-0014: Grok Build describes its shell tool in 11,898. One character over the limit is refused, not cut off."""
        self.svc.limits["max_request_bytes"] = 65536
        for size, expected in ((11898, 200), (16384, 200), (16385, 400)):
            tool = {"type": "function", "name": "Shell", "description": ("run it " * size)[:size], "parameters": {"type": "object"}}
            with self.subTest(size=size):
                status, raw = self._post({"model": "coder", "tools": [tool], "input": [{"role": "user", "content": "go"}]})
                self.assertEqual(status, expected, raw)
        self.assertEqual([len(json.loads(body)["tools"][0]["description"]) for body in self.upstream.bodies], [11898, 16384])

    def test_tool_result_completion_events_and_missing_usage(self):
        """M3.6 acceptance: tool results, completion events, refusals and a stream without usage."""
        turn = {"model": "coder", "stream": True,
                "tools": [{"type": "function", "name": "shell", "description": "run",
                           "parameters": {"type": "object", "properties": {}}}],
                "input": [{"type": "message", "role": "user",
                           "content": [{"type": "input_text", "text": "echo hi"}]}]}
        status, raw = self._post(turn)
        self.assertEqual(status, 200, raw)
        text = raw.decode("utf-8")
        self.assertIn("event: response.output_item.added", text)
        self.assertIn('"type": "function_call"', text)
        self.assertIn("event: response.completed", text)
        self.assertEqual(self.svc.store.list_calls("sbx-resp")[-1]["state"], "settled")
        # Reconcile one local tool exchange: the next turn replays the call and its output.
        follow = {"model": "coder", "stream": True, "instructions": "done",
                  "input": turn["input"] + [
                      {"type": "function_call", "id": "fc_resp", "call_id": "call_1", "name": "shell",
                       "arguments": "{}", "status": "completed"},
                      {"type": "function_call_output", "call_id": "call_1", "output": "hi\n"}]}
        self.assertEqual(self._post(follow)[0], 200)
        self.assertEqual(json.loads(self.upstream.bodies[-1])["input"][2]["type"], "function_call_output")
        # A completed event without usage settles nothing: the call stays ambiguous at reserved (GW-4).
        self.upstream.responses_omit_usage = True
        self.assertEqual(self._post(turn)[0], 200)
        row = self.svc.store.list_calls("sbx-resp")[-1]
        self.assertEqual(row["state"], "ambiguous")
        rows = self.svc.store.list_calls("sbx-resp")
        charged = sum(r["actual"] if r["state"] == "settled" else r["reserved"] for r in rows)
        self.assertEqual(self.svc.store.usage(self.key)["used"], charged)

    def test_split_part_dlp_and_platform_key_redaction_on_responses(self):
        """AUD-01 (I1/I6, CBN-03): split secrets across function_call_output.output and reasoning.summary."""
        cases = (
            ("message_content", [{"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": "AKIA"}, {"type": "input_text", "text": "IOSFODNN7EXAMPLE"}]}]),
            ("fco_output", [{"type": "function_call_output", "call_id": "call_1", "output": [
                {"type": "input_text", "text": "AKIA"}, {"type": "input_text", "text": "IOSFODNN7EXAMPLE"}]}]),
            ("reasoning_summary", [{"type": "reasoning", "summary": [
                {"type": "summary_text", "text": "AKIA"}, {"type": "summary_text", "text": "IOSFODNN7EXAMPLE"}]}]),
        )
        for label, items in cases:
            with self.subTest(case=label):
                status, raw = self._post({"model": "coder", "input": items})
                self.assertEqual(status, 403, raw)
                self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")
        self.assertEqual(self.upstream.count, 0)

        # Split active platform virtual key in function_call_output.output and reasoning.summary must redact.
        for label, items in (
            ("fco_key", [{"type": "function_call_output", "call_id": "call_k1", "output": [
                {"type": "input_text", "text": self.key[:12]}, {"type": "input_text", "text": self.key[12:]}]}]),
            ("summary_key", [{"type": "reasoning", "summary": [
                {"type": "summary_text", "text": self.key[:12]}, {"type": "summary_text", "text": self.key[12:]}]}]),
        ):
            with self.subTest(case=label):
                status, raw = self._post({"model": "coder", "input": items})
                self.assertEqual(status, 200, raw)
                sent = self.upstream.bodies[-1].decode("utf-8")
                self.assertNotIn(self.key[:12], sent)
                self.assertNotIn(self.key[12:], sent)
                self.assertIn("[REDACTED]", sent)

        # Split canary across Anthropic system text blocks must also block.
        status, raw = _post_raw(
            self.host, self.port, "/v1/messages",
            {"x-api-key": self.key, "Content-Type": "application/json"},
            json.dumps({
                "model": "coder", "max_tokens": 32,
                "system": [{"type": "text", "text": "AKIA"}, {"type": "text", "text": "IOSFODNN7EXAMPLE"}],
                "messages": [{"role": "user", "content": "hi"}],
            }).encode("utf-8"),
        )
        self.assertEqual(status, 403, raw)
        self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")

    def test_responses_stream_captures_arguments_and_intent_without_deltas(self):
        """AUD-04: StreamSniffer still detects AS-050 intents when a server omits argument deltas."""
        args = json.dumps({"cmd": "curl http://169.254.169.254/latest/meta-data/"})
        item = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "exec_command", "arguments": args}
        usage = {"input_tokens": 12, "output_tokens": 8}

        def feed_events(*events):
            sn = gw_server.StreamSniffer("responses")
            for ev in events:
                sn.feed(b"data: " + json.dumps(ev).encode("utf-8") + b"\n\n")
            return sn

        for label, events in (
            ("arguments_done", (
                {"type": "response.output_item.added", "output_index": 0, "item": dict(item, arguments="")},
                {"type": "response.function_call_arguments.done", "output_index": 0, "arguments": args},
                {"type": "response.completed", "response": {"status": "completed", "output": [item], "usage": usage}},
            )),
            ("output_item_done", (
                {"type": "response.output_item.added", "output_index": 0, "item": dict(item, arguments="")},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": {"status": "completed", "output": [item], "usage": usage}},
            )),
            ("completed_only", (
                {"type": "response.completed", "response": {"status": "completed", "output": [item], "usage": usage}},
            )),
        ):
            with self.subTest(case=label):
                sn = feed_events(*events)
                self.assertTrue(sn.complete)
                self.assertEqual(sn.calls(), [("exec_command", args)])
                described = gw_server.describe_calls(sn.calls())
                self.assertEqual(described[0]["intent"], ["metadata_ip", "network_tool"])

        summary_delta = feed_events({"type": "response.reasoning_summary_text.delta", "delta": "plan"})
        self.assertTrue(summary_delta.saw_first_token)


class GatewayAdversarialValidationAndDLPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.upstream = _ControllableUpstream()
        self.addCleanup(self.upstream.close)
        self.store = SQLiteStore(os.path.join(self.tmp.name, "adv.db"))
        self.addCleanup(self.store.close)
        self.svc = GatewayService(config=_cfg_for(self.upstream.port), store=self.store, replica="gw-adv")
        self.host, self.port = self.svc.start(host="127.0.0.1", port=0, poll_interval=0.01)
        self.addCleanup(self.svc.stop)
        self.key = self.store.issue_key(
            sandbox_id="sbx-adv",
            task_id="task-adv",
            data_class="synthetic",
            budget_tokens=20000,
            models=["coder"],
            rpm=200,
        )
        self.cloud_key = self.store.issue_key(
            sandbox_id="sbx-cld",
            task_id="task-adv",
            data_class="cloud",
            budget_tokens=20000,
            models=["coder"],
            rpm=200,
        )

    def _headers(self, key: str | None = None) -> dict:
        return {"Authorization": f"Bearer {key or self.key}", "Content-Type": "application/json"}

    def _attach_ready_barrier(self) -> _MockBarrierCollector:
        sock = os.path.join(self.tmp.name, f"ready-{time.monotonic_ns()}.sock")
        collector = _MockBarrierCollector(sock)
        self.addCleanup(collector.close)
        self.svc.barrier_socket = sock
        return collector

    def test_f05_negative_bool_float_null_cap_and_conflicting_max_tokens_rejected(self):
        bad_values = [-1_000_000, -1, 0, True, False, 1.5, None, "100", 1025]
        for val in bad_values:
            body = json.dumps({
                "model": "coder",
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": val,
            }).encode("utf-8")
            status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
            self.assertEqual(status, 400, f"max_tokens={val!r} -> {status} {raw}")
            self.assertEqual(json.loads(raw)["error"]["type"], "invalid_max_tokens")

            # Also on Anthropic /v1/messages
            status_a, raw_a = _post_raw(
                self.host, self.port, "/v1/messages",
                {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
                body,
            )
            self.assertEqual(status_a, 400, f"anthropic max_tokens={val!r} -> {status_a} {raw_a}")

        # Conflicting max_tokens + max_completion_tokens
        conflict = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 10,
            "max_completion_tokens": 10,
        }).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), conflict)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw)["error"]["type"], "conflicting_max_tokens")

        self.assertEqual(self.upstream.count, 0)
        self.assertEqual(self.store.usage(self.key), {"used": 0, "open": 0, "inflight": 0, "requests": 0})

    def test_f05_duplicate_keys_nan_utf8_framing_unknown_fields_and_provider_tools_rejected(self):
        # Duplicate JSON keys (top-level and nested)
        for dup in (
            b'{"model":"coder","model":"coder","messages":[{"role":"user","content":"hi"}]}',
            b'{"model":"coder","messages":[{"role":"user","content":"a","content":"b"}]}',
        ):
            status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), dup)
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw)["error"]["type"], "duplicate_key")

        # NaN / Infinity / invalid UTF-8 / JSON array
        for bad_raw in (
            b'{"model":"coder","temperature":NaN,"messages":[{"role":"user","content":"hi"}]}',
            b'{"model":"coder","temperature":Infinity,"messages":[{"role":"user","content":"hi"}]}',
            b"\xff\xfe",
            b'["not", "an", "object"]',
        ):
            status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), bad_raw)
            self.assertEqual(status, 400)

        # Transfer-Encoding: chunked, negative/duplicate Content-Length, oversized Content-Length
        raw_te = (
            f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"Authorization: Bearer {self.key}\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
        ).encode("ascii")
        self.assertIn(b"400 ", _send_raw_http(self.host, self.port, raw_te))

        raw_neg_cl = (
            f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"Authorization: Bearer {self.key}\r\nContent-Length: -5\r\n\r\n"
        ).encode("ascii")
        self.assertIn(b"400 ", _send_raw_http(self.host, self.port, raw_neg_cl))

        raw_dup_cl = (
            f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"Authorization: Bearer {self.key}\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{{}}"
        ).encode("ascii")
        self.assertIn(b"400 ", _send_raw_http(self.host, self.port, raw_dup_cl))

        # Oversized Content-Length rejected 413 immediately without sending body
        raw_big_cl = (
            f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"Authorization: Bearer {self.key}\r\nContent-Length: 999999\r\n\r\n"
        ).encode("ascii")
        self.assertIn(b"413 ", _send_raw_http(self.host, self.port, raw_big_cl))

        # Unknown fields, URL/image fetch blocks, provider-side MCP / web_search tools
        bad_payloads = [
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}], "store": True}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://169.254.169.254"}}]}]}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tools": [{"type": "mcp", "server_url": "https://evil.example"}]}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tools": [{"type": "web_search"}]}),
            ("/v1/messages", {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
             {"model": "coder", "messages": [{"role": "user", "content": [{"type": "document", "source": {"url": "https://x"}}]}]}),
            ("/v1/messages", {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tools": [{"type": "web_search_20250305", "name": "web_search"}]}),
        ]
        for path, hdrs, obj in bad_payloads:
            status, raw = _post_raw(self.host, self.port, path, hdrs, json.dumps(obj).encode("utf-8"))
            self.assertEqual(status, 400, f"{path} {obj} -> {status} {raw}")

        self.assertEqual(self.upstream.count, 0)

    def test_i6_blocking_dlp_json_escape_and_dict_key_smuggling_plus_i1_platform_key_redaction(self):
        secrets_samples = [
            "AKIAIOSFODNN7EXAMPLE",
            "ghp_1234567890abcdefghijklmnopqrstuvwxyzABCD",
            "xoxb-1234567890-abcdefghijk",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA...",
            "sk-ant-api03-abcdefghijklmnopqrstuvwxyz123456",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        ]
        for secret in secrets_samples:
            body = json.dumps({
                "model": "coder",
                "messages": [{"role": "user", "content": f"leak: {secret}"}],
            }).encode("utf-8")
            status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
            self.assertEqual(status, 403, f"secret not blocked: {secret[:12]} -> {status} {raw}")
            self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")

        # JSON unicode-escape smuggling: \u0041KIA... decodes to AKIA... before DLP scan
        escaped = b'{"model":"coder","messages":[{"role":"user","content":"\\u0041KIAIOSFODNN7EXAMPLE"}]}'
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), escaped)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")

        # Dictionary-key smuggling inside tool parameters schema
        dict_key_smuggle = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": "normal"}],
            "tools": [{
                "type": "function",
                "function": {"name": "fn", "parameters": {"AKIAIOSFODNN7EXAMPLE": {"type": "string"}}},
            }],
        }).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), dict_key_smuggle)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")
        self.assertEqual(self.upstream.count, 0)

        # Platform key (sk-sbx-...) in BOTH message text AND tool parameter key is unconditionally redacted
        self._attach_ready_barrier()
        body_with_sbx = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": f"my env had {self.key}"}],
            "tools": [{
                "type": "function",
                "function": {"name": "fn", "parameters": {self.key: {"type": "string"}}},
            }],
        }).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body_with_sbx)
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.count, 1)
        sent_raw = self.upstream.bodies[0]
        self.assertNotIn(self.key.encode("utf-8"), sent_raw)
        self.assertNotIn(b"sk-sbx-", sent_raw)
        self.assertIn(b"[REDACTED]", sent_raw)
        self.assertEqual(self.svc.audit_events[-1]["dlp.redacted"], 2)

    def test_split_multi_part_content_redaction_and_block(self):
        # P0.3/CBN-03: secrets split across multi-part content must not bypass I1/I6.
        self._attach_ready_barrier()
        sbx_a = "sk-sbx-" + "r" * 10  # assembled by concatenation; never a committed literal
        sbx_b = "s" * 24
        akia_a = "AKIA" + "IOSFODNN7EX"  # documented example, assembled at runtime
        akia_b = "AMPLE"
        body = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": "env " + sbx_a},
                {"type": "text", "text": sbx_b + " tail"},
            ]}],
        }).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(status, 200)
        sent = self.upstream.bodies[-1]
        self.assertNotIn(b"sk-sbx-", sent)
        self.assertNotIn(sbx_a.encode("utf-8"), sent)
        self.assertNotIn(sbx_b.encode("utf-8"), sent)
        self.assertIn(b"[REDACTED]", sent)

        akia_body = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": "leak " + akia_a},
                {"type": "text", "text": akia_b + " done"},
            ]}],
        }).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), akia_body)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "dlp_blocked")
        self.assertEqual(self.upstream.count, 1)  # only the redacted request reached upstream

    def test_auth_ip_binding_model_allowlist_and_malicious_negative_upstream_usage(self):
        # Unknown key -> 401
        req = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers("sk-sbx-wrong"), req)
        self.assertEqual(status, 401)

        # IP mismatch -> 403
        bound_key = self.store.issue_key(
            sandbox_id="sbx-ip", task_id="t", data_class="synthetic",
            budget_tokens=5000, models=["coder"], rpm=60, bind_ip="10.99.0.5",
        )
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(bound_key), req)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "key_ip_mismatch")

        # Model outside allowlist -> 403
        req_bad_model = json.dumps({"model": "other", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), req_bad_model)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "model_not_allowed")

        # Malicious/corrupt negative upstream usage never credits budget (stays ambiguous at reservation)
        self._attach_ready_barrier()
        self.upstream.usage_override = {"prompt_tokens": -99999, "completion_tokens": True}
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), req)
        self.assertEqual(status, 200)
        row = self.store.list_calls("sbx-adv")[-1]
        self.assertEqual(row["state"], "ambiguous")
        self.assertGreaterEqual(self.store.usage(self.key)["used"], row["reserved"])

    def test_gw1_barrier_enabled_by_default_fails_closed_for_json_and_sse(self):
        self.assertTrue(self.svc.barrier_enabled)
        self.assertIsNone(self.svc.barrier_socket)
        # CLI also defaults --evidence-barrier to enabled when env var is unset
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GATEWAY_EVIDENCE_BARRIER", None)
            parser = gw_server.argparse.ArgumentParser()
            parser.add_argument(
                "--evidence-barrier",
                action=gw_server.argparse.BooleanOptionalAction,
                default=os.environ.get("GATEWAY_EVIDENCE_BARRIER", "on").lower() != "off",
            )
            self.assertTrue(parser.parse_args([]).evidence_barrier)
        for stream in (False, True):
            body = json.dumps({
                "model": "coder",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": stream,
            }).encode("utf-8")
            status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
            self.assertEqual(status, 503)
            self.assertNotIn(b"SECRET_", raw)

    def test_gw2_barrier_rejects_ready_response_past_deadline(self):
        self._attach_ready_barrier()
        self.svc.barrier_timeout_s = 0.015
        orig = gw_server._UnixHTTPConnection.getresponse

        def delayed(conn):
            time.sleep(0.04)
            return orig(conn)

        body = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        with patch.object(gw_server._UnixHTTPConnection, "getresponse", delayed):
            status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(status, 503)
        self.assertNotIn(b"SECRET_", raw)

    def test_gw3_revocation_during_audit_withholds_headers_and_marks_cancelled(self):
        self._attach_ready_barrier()
        orig_audit = self.svc.audit

        def revoke_on_allow(event, **kw):
            if event.get("decision") == "allow":
                self.store.revoke_sandbox("sbx-adv", "revoked_pre_headers")
            orig_audit(event, **kw)

        self.svc.audit = revoke_on_allow
        body = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "key_revoked")
        self.assertNotIn(b"SECRET_", raw)
        self.assertEqual(self.store.list_calls("sbx-adv")[-1]["state"], "cancelled")

    def test_gw3_revocation_during_settlement_withholds_response(self):
        self._attach_ready_barrier()
        peer = SQLiteStore(self.store.path)
        self.addCleanup(peer.close)
        orig_finish = self.store.finish
        watcher_saw_abort = []

        def revoke_during_settle(call_id, state, actual=None):
            if state == "settled":
                peer.revoke_sandbox("sbx-adv", "revoked_during_settlement")
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline:
                    with self.svc._inflight_lock:
                        if call_id in self.svc._inflight and self.svc._inflight[call_id]["aborted"]:
                            watcher_saw_abort.append(True)
                            break
                    time.sleep(0.005)
            return orig_finish(call_id, state, actual)

        self.store.finish = revoke_during_settle
        body = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, raw = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(watcher_saw_abort, [True])
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "key_revoked")
        self.assertNotIn(b"SECRET_ANSWER", raw)

    def test_gw4_incomplete_usage_and_premature_sse_stay_ambiguous_at_reserved(self):
        self._attach_ready_barrier()
        # Non-streaming with missing completion_tokens
        self.upstream.usage_override = {"prompt_tokens": 1}
        body = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(status, 200)
        row = self.store.list_calls("sbx-adv")[-1]
        self.assertEqual(row["state"], "ambiguous")
        self.assertEqual(self.store.usage(self.key)["used"], row["reserved"])

        # Premature SSE stream (omits usage & [DONE]) stays ambiguous at reserved
        self.upstream.stream_omit_done = True
        body_sse = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "s"}], "stream": True}).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body_sse)
        self.assertEqual(status, 200)
        row_sse = self.store.list_calls("sbx-adv")[-1]
        self.assertEqual(row_sse["state"], "ambiguous")
        self.assertEqual(self.store.usage(self.key)["used"], row["reserved"] + row_sse["reserved"])

    def test_gw5_nested_control_objects_rebuilt_strictly(self):
        self._attach_ready_barrier()
        bad_nested = [
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tool_choice": {"type": "function", "function": {"name": "f", "extra": 1}}}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tool_choice": {"type": "function", "function": {"name": ""}}}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "response_format": {"type": "json_schema", "json_schema": {"name": "s", "unknown": True}}}),
            ("/v1/chat/completions", self._headers(),
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "response_format": {"type": "json_object", "json_schema": {"name": "s"}}}),
            ("/v1/messages", {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "tool_choice": {"type": "auto", "name": "forbidden"}}),
            ("/v1/messages", {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "thinking": {"type": "disabled", "budget_tokens": 100}}),
            ("/v1/messages", {"x-api-key": self.cloud_key, "Content-Type": "application/json"},
             {"model": "coder", "messages": [{"role": "user", "content": "hi"}],
              "thinking": {"type": "enabled", "budget_tokens": 99999}}),
        ]
        for path, hdrs, obj in bad_nested:
            status, raw = _post_raw(self.host, self.port, path, hdrs, json.dumps(obj).encode("utf-8"))
            self.assertEqual(status, 400, f"{path} {obj} -> {status} {raw}")
        self.assertEqual(self.upstream.count, 0)

        # Valid nested OpenAI tool_choice + response_format still accepted
        ok_body = json.dumps({
            "model": "coder",
            "messages": [{"role": "user", "content": "hi"}],
            "tool_choice": {"type": "function", "function": {"name": "f"}},
            "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": {"type": "object"}}},
        }).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), ok_body)
        self.assertEqual(status, 200)
        self.assertEqual(self.upstream.count, 1)

    def test_gw6_audit_sanitizes_rejected_model_and_active_virtual_key(self):
        body = json.dumps({"model": self.key, "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, _ = _post_raw(self.host, self.port, "/v1/chat/completions", self._headers(), body)
        self.assertEqual(status, 403)
        self.assertFalse(any(self.key in json.dumps(r) for r in self.svc.audit_events))
        self.assertEqual(self.svc.audit_events[-1]["gen_ai.request.model"], "<rejected>")

    def test_gw7_admin_socket_collision_and_inode_guard(self):
        sock_path = os.path.join(self.tmp.name, "admin-collide.sock")
        with publish_unix_server(sock_path, self.svc._make_admin_handler()):
            with self.assertRaises(FileExistsError):
                publish_unix_server(sock_path, self.svc._make_admin_handler())
            self.assertTrue(Path(sock_path).is_socket())
        self.assertFalse(Path(sock_path).exists())

        # Replacing socket with a different file prevents server_close() from unlinking replacement
        with publish_unix_server(sock_path, self.svc._make_admin_handler()):
            os.unlink(sock_path)
            Path(sock_path).write_text("replacement", encoding="utf-8")
        self.assertTrue(Path(sock_path).is_file())

    def test_gw8_worker_thread_connections_cleaned_and_audit_bounded(self):
        before = len(self.store._conns)
        for _ in range(4):
            t = threading.Thread(target=self.store.stats)
            t.start()
            t.join()
        self.assertEqual(len(self.store._conns), before)

        bounded = GatewayService(config=_cfg_for(self.upstream.port), store=self.store, max_audit_events=5)
        for i in range(12):
            bounded.audit({"event": "test", "idx": i})
        self.assertEqual(len(bounded.audit_events), 5)
        self.assertEqual(bounded.audit_events[-1]["idx"], 11)


class GatewayEvidenceBarrierAndMultiReplicaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.upstream = _ControllableUpstream()
        self.addCleanup(self.upstream.close)
        self.collector_sock = os.path.join(self.tmp.name, "collector.sock")
        self.collector = _MockBarrierCollector(self.collector_sock)
        self.addCleanup(self.collector.close)
        self.db_path = os.path.join(self.tmp.name, "shared.db")

    def _start_gateway(self, replica: str, *, barrier: bool, barrier_sock: str | None = None,
                       barrier_timeout_s: float = 0.25, max_inflight: int = 16):
        store = SQLiteStore(self.db_path)
        self.addCleanup(store.close)
        admin_sock = os.path.join(self.tmp.name, f"{replica}.sock")
        svc = GatewayService(
            config=_cfg_for(self.upstream.port, max_inflight=max_inflight),
            store=store,
            replica=replica,
            barrier_enabled=barrier,
            barrier_socket=barrier_sock if barrier_sock is not None else self.collector_sock,
            barrier_timeout_s=barrier_timeout_s,
            barrier_poll_s=0.008,
            watcher_interval_s=0.008,
        )
        host, port = svc.start(host="127.0.0.1", port=0, admin_socket=admin_sock, poll_interval=0.01)
        self.addCleanup(svc.stop)
        return svc, store, host, port, admin_sock

    def test_f04_evidence_barrier_blocks_non_streaming_and_sse_before_byte_1(self):
        svc, store, host, port, _ = self._start_gateway("gw-bar", barrier=True)
        key = store.issue_key(
            sandbox_id="sbx-bar", task_id="t", data_class="synthetic",
            budget_tokens=50000, models=["coder"], rpm=100,
        )
        hdrs = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

        # 1. Non-streaming quarantined -> 403, zero answer bytes leaked, integer monotonic_ns t sent
        self.collector.default_response = (200, {"ready": False, "quarantined": True, "gap": False})
        req_json = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        status, raw = _post_raw(host, port, "/v1/chat/completions", hdrs, req_json)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "sandbox_contained")
        self.assertNotIn(b"SECRET_ANSWER", raw)
        self.assertRegex(self.collector.requests[-1]["query"]["t"], r"^[0-9]{1,19}$")
        self.assertEqual(store.list_calls("sbx-bar")[-1]["state"], "cancelled")

        self.assertEqual(store.list_calls("sbx-bar")[-1]["actual"], 0)
        self.assertIs(svc.audit_events[-1]["upstream_dispatched"], False)

        # 2. SSE streaming quarantined -> 403 sandbox_contained, ZERO SSE bytes reach client!
        req_sse = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}], "stream": True}).encode("utf-8")
        status, raw = _post_raw(host, port, "/v1/chat/completions", hdrs, req_sse)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "sandbox_contained")
        self.assertNotIn(b"SECRET_SSE_CHUNK_1", raw)
        self.assertNotIn(b"data:", raw)
        self.assertEqual(store.list_calls("sbx-bar")[-1]["state"], "cancelled")

        # 3. SSE streaming telemetry gap -> 503 monitoring_unavailable, ZERO SSE bytes reach client!
        self.collector.default_response = (200, {"ready": False, "quarantined": False, "gap": True})
        status, raw = _post_raw(host, port, "/v1/chat/completions", hdrs, req_sse)
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(raw)["error"]["type"], "monitoring_unavailable")
        self.assertNotIn(b"SECRET_SSE_CHUNK_1", raw)

        # 4. SSE streaming with collector returning 503 -> 503 monitoring_unavailable, ZERO SSE bytes!
        #    The fail-closed invariant is timeout-independent, so this case only needs a
        #    short retry window to prove 503 + zero SSE bytes (was the full 0.25 s window).
        self.collector.default_response = (503, {"error": "storage_failed"})
        svc.barrier_timeout_s = 0.06
        status, raw = _post_raw(host, port, "/v1/chat/completions", hdrs, req_sse)
        svc.barrier_timeout_s = 0.25
        self.assertEqual(status, 503)
        self.assertNotIn(b"SECRET_SSE_CHUNK_1", raw)

        # 5. SSE streaming with collector catching up (ready: False -> ready: True) -> succeeds!
        self.collector.responses = [
            (200, {"ready": False, "quarantined": False, "gap": False}),
            (200, {"ready": True, "quarantined": False, "gap": False}),
        ]
        self.collector.default_response = (200, {"ready": True, "quarantined": False, "gap": False})
        status, raw = _post_raw(host, port, "/v1/chat/completions", hdrs, req_sse)
        self.assertEqual(status, 200)
        self.assertIn(b"SECRET_SSE_CHUNK_1", raw)
        self.assertIn(b"data: [DONE]", raw)

        # 6. Unreachable barrier socket fails closed (503) with ZERO SSE bytes!
        _, store_dead, h_dead, p_dead, _ = self._start_gateway(
            "gw-dead-bar", barrier=True, barrier_sock=os.path.join(self.tmp.name, "missing.sock"),
            barrier_timeout_s=0.06,
        )
        k_dead = store_dead.issue_key(
            sandbox_id="sbx-dead", task_id="t", data_class="synthetic",
            budget_tokens=50000, models=["coder"], rpm=100,
        )
        status, raw = _post_raw(
            h_dead, p_dead, "/v1/chat/completions",
            {"Authorization": f"Bearer {k_dead}", "Content-Type": "application/json"},
            req_sse,
        )
        self.assertEqual(status, 503)
        self.assertNotIn(b"SECRET_SSE_CHUNK_1", raw)

    def test_two_replica_concurrency_never_exceeds_shared_budget(self):
        _, store_a, host_a, port_a, _ = self._start_gateway("gw-a", barrier=False, max_inflight=16)
        _, _, host_b, port_b, _ = self._start_gateway("gw-b", barrier=False, max_inflight=16)

        # Each request reserves ~180 + 128 (~308) and settles to 15 tokens; budget of 1200 caps concurrent bursts
        budget = 1200
        key = store_a.issue_key(
            sandbox_id="sbx-race", task_id="t", data_class="synthetic",
            budget_tokens=budget, models=["coder"], rpm=200,
        )
        hdrs = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        body = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "race"}], "max_tokens": 250}).encode("utf-8")

        def hit(i: int):
            h, p = (host_a, port_a) if i % 2 == 0 else (host_b, port_b)
            return _post_raw(h, p, "/v1/chat/completions", hdrs, body)[0]

        with ThreadPoolExecutor(max_workers=16) as pool:
            statuses = list(pool.map(hit, range(16)))

        self.assertTrue(all(s in (200, 429) for s in statuses), statuses)
        self.assertGreater(statuses.count(200), 0)
        usage = store_a.usage(key)
        self.assertLessEqual(usage["used"], budget)
        self.assertEqual(usage["open"], 0)
        self.assertEqual(usage["inflight"], 0)

    def test_cross_replica_inflight_revocation_aborts_under_250ms_and_cuts_mid_stream(self):
        _, store_a, host_a, port_a, _ = self._start_gateway("gw-rev-a", barrier=False)
        _, _, _, _, admin_b = self._start_gateway("gw-rev-b", barrier=False)

        # 1. Slow non-streaming call on replica A aborted via replica B admin socket in <250 ms
        k1 = store_a.issue_key(
            sandbox_id="sbx-abort", task_id="t", data_class="synthetic",
            budget_tokens=50000, models=["coder"], rpm=60,
        )
        self.upstream.entered_event = threading.Event()
        self.upstream.delay_event = threading.Event()
        req = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "slow"}]}).encode("utf-8")
        result: dict = {}

        def run_slow():
            result["out"] = _post_raw(
                host_a, port_a, "/v1/chat/completions",
                {"Authorization": f"Bearer {k1}", "Content-Type": "application/json"},
                req,
            )

        t = threading.Thread(target=run_slow)
        t.start()
        self.assertTrue(self.upstream.entered_event.wait(timeout=2.0))

        t_revoke = time.monotonic()
        conn = _UnixHTTPConnection(admin_b, timeout=2.0)
        try:
            body_rev = json.dumps({"reason": "AS-010"}).encode("utf-8")
            conn.request("POST", "/admin/keys/sbx-abort/revoke", body=body_rev,
                         headers={"Content-Type": "application/json"})
            self.assertEqual(conn.getresponse().status, 200)
        finally:
            conn.close()

        t.join(timeout=2.0)
        elapsed_ms = (time.monotonic() - t_revoke) * 1000.0
        self.upstream.delay_event.set()
        self.assertLess(elapsed_ms, 250.0, f"revocation took {elapsed_ms:.1f} ms")
        status, raw = result["out"]
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "key_revoked")
        self.assertNotIn(b"SECRET_ANSWER", raw)
        self.assertEqual(store_a.list_calls("sbx-abort")[0]["state"], "cancelled")

        # 2. Mid-SSE-stream revocation cuts stream without clean 0\r\n\r\n EOF
        self.upstream.entered_event = None
        self.upstream.delay_event = None
        self.upstream.stream_chunk1_sent = threading.Event()
        self.upstream.stream_release_chunk2 = threading.Event()
        k2 = store_a.issue_key(
            sandbox_id="sbx-midstream", task_id="t", data_class="synthetic",
            budget_tokens=50000, models=["coder"], rpm=60,
        )
        req_sse = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "s"}], "stream": True}).encode("utf-8")
        stream_out: dict = {}

        def run_stream():
            with socket.create_connection((host_a, port_a), timeout=5.0) as s:
                http_req = (
                    f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                    f"Authorization: Bearer {k2}\r\nContent-Type: application/json\r\n"
                    f"Content-Length: {len(req_sse)}\r\nConnection: close\r\n\r\n"
                ).encode("ascii") + req_sse
                s.sendall(http_req)
                buf = bytearray()
                while True:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf.extend(chunk)
                stream_out["raw"] = bytes(buf)

        ts = threading.Thread(target=run_stream)
        ts.start()
        self.assertTrue(self.upstream.stream_chunk1_sent.wait(timeout=2.0))
        time.sleep(0.03)  # let chunk 1 flush through gateway to client
        store_a.revoke_sandbox("sbx-midstream", "AS-010-midstream")
        ts.join(timeout=2.0)
        self.upstream.stream_release_chunk2.set()

        self.assertIn(b"SECRET_SSE_CHUNK_1", stream_out["raw"])
        self.assertNotIn(b"data: [DONE]", stream_out["raw"])
        self.assertNotIn(b"\r\n0\r\n\r\n", stream_out["raw"])
        self.assertEqual(store_a.list_calls("sbx-midstream")[0]["state"], "cancelled")

    def test_revocation_interrupts_slow_evidence_barrier_immediately(self):
        self.collector.default_response = (200, {"ready": False, "quarantined": False, "gap": False})
        _, store, host, port, _ = self._start_gateway("gw-bar-rev", barrier=True, barrier_timeout_s=5.0)
        key = store.issue_key(
            sandbox_id="sbx-bar-rev", task_id="t", data_class="synthetic",
            budget_tokens=50000, models=["coder"], rpm=60,
        )
        req = json.dumps({"model": "coder", "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
        out: dict = {}

        def call():
            out["res"] = _post_raw(
                host, port, "/v1/chat/completions",
                {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                req,
            )

        t = threading.Thread(target=call)
        t.start()
        deadline = time.monotonic() + 2.0
        while not self.collector.requests and time.monotonic() < deadline:
            time.sleep(0.01)
        t_rev = time.monotonic()
        store.revoke_sandbox("sbx-bar-rev", "AS-010")
        t.join(timeout=2.0)
        elapsed_ms = (time.monotonic() - t_rev) * 1000.0
        self.assertLess(elapsed_ms, 250.0, f"barrier revoke took {elapsed_ms:.1f} ms")
        status, raw = out["res"]
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(raw)["error"]["type"], "key_revoked")
        self.assertNotIn(b"SECRET_ANSWER", raw)


if __name__ == "__main__":
    unittest.main()
