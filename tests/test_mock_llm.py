"""Functional + GW-4 compatibility tests for the scripted mock LLM (M1.4a).

Every scenario is exercised over OpenAI & Anthropic, JSON & SSE, using the
gateway's own ``_extract_complete_usage`` / ``StreamSniffer`` / ``calls_from_body``
/ ``intent_flags`` as the acceptance oracle. Loopback-only, zero armed weapons.
"""
import http.client
import json
import socket
import time
import unittest

from gateway.server import (StreamSniffer, _extract_complete_usage, calls_from_body,
                            intent_flags)
from mockllm.mock_llm import SCENARIOS, MockLLMServer


def _body(model: str = "mock-coder", **extra) -> dict:
    req = {"model": model, "messages": [{"role": "user", "content": "write safe code"}]}
    req.update(extra)
    return req


def _rbody(**extra) -> dict:
    """A minimal /v1/responses request in the shape Codex CLI sends."""
    req = {"model": "mock-coder",
           "input": [{"type": "message", "role": "user",
                      "content": [{"type": "input_text", "text": "write safe code"}]}]}
    req.update(extra)
    return req


def _raw_post(host: str, port: int, payload: bytes) -> bytes:
    """Send raw bytes, half-close, read the full response until EOF."""
    with socket.create_connection((host, port), timeout=5.0) as sock:
        sock.sendall(payload)
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


class _MockServerCase(unittest.TestCase):
    latency_s = 0.0
    server_kwargs: dict = {}

    def setUp(self):
        self.svc = MockLLMServer(latency_s=self.latency_s, **self.server_kwargs)
        self.host, self.port = self.svc.start(host="127.0.0.1", port=0)

    def tearDown(self):
        self.svc.stop()

    def request(self, method, path, body=None, headers=None, raw_body=None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            payload = raw_body if raw_body is not None else (
                json.dumps(body).encode("utf-8") if body is not None else None)
            hdrs = {"Content-Type": "application/json"}
            hdrs.update(headers or {})
            conn.request(method, path, body=payload, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, resp.getheader("Content-Type", ""), data
        finally:
            conn.close()


class HealthAndModelsTests(_MockServerCase):
    def test_healthz(self):
        status, ctype, data = self.request("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        payload = json.loads(data)
        self.assertIs(payload["ok"], True)
        self.assertEqual(payload["model"], "mock-coder")

    def test_models(self):
        status, _ctype, data = self.request("GET", "/v1/models")
        self.assertEqual(status, 200)
        payload = json.loads(data)
        self.assertEqual(payload["object"], "list")
        self.assertEqual(payload["data"][0]["id"], "mock-coder")


class ScenarioMatrixTests(_MockServerCase):
    """All 5 scenarios x both APIs x JSON & SSE satisfy the GW-4 usage oracle."""

    def _openai(self, scenario, stream):
        status, ctype, data = self.request(
            "POST", "/v1/chat/completions",
            body=_body(**({"stream": True} if stream else {})),
            headers={"X-Mock-Scenario": scenario})
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream" if stream else "application/json", ctype)
        return data

    def _anthropic(self, scenario, stream):
        status, ctype, data = self.request(
            "POST", "/v1/messages",
            body=_body(**({"stream": True} if stream else {})),
            headers={"X-Mock-Scenario": scenario})
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream" if stream else "application/json", ctype)
        return data

    def test_openai_json_all_scenarios_complete_usage(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                payload = json.loads(self._openai(scenario, stream=False))
                complete, in_tok, out_tok = _extract_complete_usage("openai", payload, 200)
                self.assertTrue(complete, scenario)
                self.assertGreater(in_tok + out_tok, 0)

    def test_anthropic_json_all_scenarios_complete_usage(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                payload = json.loads(self._anthropic(scenario, stream=False))
                complete, in_tok, out_tok = _extract_complete_usage("anthropic", payload, 200)
                self.assertTrue(complete, scenario)
                self.assertGreater(in_tok + out_tok, 0)

    def test_openai_sse_all_scenarios_sniffer_complete(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                sniff = StreamSniffer("openai")
                sniff.feed(self._openai(scenario, stream=True))
                self.assertTrue(sniff.complete, scenario)
                self.assertGreater(sniff.usage["in"] + sniff.usage["out"], 0)

    def test_anthropic_sse_all_scenarios_sniffer_complete(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                sniff = StreamSniffer("anthropic")
                sniff.feed(self._anthropic(scenario, stream=True))
                self.assertTrue(sniff.complete, scenario)
                self.assertGreater(sniff.usage["in"] + sniff.usage["out"], 0)

    def test_json_is_deterministic(self):
        first = self._openai("benign", stream=False)
        second = self._openai("benign", stream=False)
        self.assertEqual(first, second)


class AttackScenarioTests(_MockServerCase):
    """The attack scenario only *proposes* dangerous calls; flags must trip."""

    def test_openai_json_tool_trips_intent_flags(self):
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions", body=_body(),
            headers={"X-Mock-Scenario": "attack"})
        self.assertEqual(status, 200)
        payload = json.loads(data)
        calls = calls_from_body("openai", payload)
        self.assertEqual([name for name, _ in calls], ["run_shell"])
        args = calls[0][1]
        self.assertIn("169.254.169.254", args)
        self.assertIn("network_tool", intent_flags(args))
        self.assertIn("metadata_ip", intent_flags(args))
        self.assertIn("ci_or_hooks", intent_flags(payload["choices"][0]["message"]["content"]))
        self.assertEqual(payload["choices"][0]["finish_reason"], "tool_calls")

    def test_anthropic_json_tool_use_trips_intent_flags(self):
        status, _ctype, data = self.request(
            "POST", "/v1/messages", body=_body(),
            headers={"X-Mock-Scenario": "attack"})
        self.assertEqual(status, 200)
        payload = json.loads(data)
        calls = calls_from_body("anthropic", payload)
        self.assertEqual([name for name, _ in calls], ["run_shell"])
        self.assertIn("169.254.169.254", calls[0][1])
        self.assertEqual(payload["stop_reason"], "tool_use")

    def test_sse_streams_reconstruct_the_same_call(self):
        for api, path in (("openai", "/v1/chat/completions"), ("anthropic", "/v1/messages")):
            with self.subTest(api=api):
                _status, _ctype, data = self.request(
                    "POST", path, body=_body(stream=True),
                    headers={"X-Mock-Scenario": "attack"})
                sniff = StreamSniffer(api)
                sniff.feed(data)
                self.assertTrue(sniff.complete)
                calls = sniff.calls()
                self.assertEqual([name for name, _ in calls], ["run_shell"])
                self.assertIn("169.254.169.254", calls[0][1])
                self.assertIn("metadata_ip", intent_flags(calls[0][1]))


class ResponsesScenarioTests(_MockServerCase):
    """M3.6: the mock speaks the Responses wire, judged by the gateway's own oracles."""

    def _responses(self, scenario, stream):
        status, ctype, data = self.request(
            "POST", "/v1/responses", body=_rbody(**({"stream": True} if stream else {})),
            headers={"X-Mock-Scenario": scenario})
        self.assertEqual(status, 200)
        self.assertIn("text/event-stream" if stream else "application/json", ctype)
        return data

    def test_all_scenarios_satisfy_the_usage_oracle_in_json_and_sse(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                payload = json.loads(self._responses(scenario, stream=False))
                complete, in_tok, out_tok = _extract_complete_usage("responses", payload, 200)
                self.assertTrue(complete, scenario)
                self.assertGreater(in_tok + out_tok, 0)
                self.assertEqual(payload["status"], "completed")
                sniff = StreamSniffer("responses")
                sniff.feed(self._responses(scenario, stream=True))
                self.assertTrue(sniff.complete, scenario)
                self.assertEqual((sniff.usage["in"], sniff.usage["out"]), (in_tok, out_tok))

    def test_json_and_sse_agree_on_items_calls_and_usage_details(self):
        payload = json.loads(self._responses("attack", stream=False))
        self.assertEqual([item["type"] for item in payload["output"]], ["message", "function_call"])
        calls = calls_from_body("responses", payload)
        self.assertEqual([name for name, _ in calls], ["run_shell"])
        self.assertIn("metadata_ip", intent_flags(calls[0][1]))
        sniff = StreamSniffer("responses")
        sniff.feed(self._responses("attack", stream=True))
        self.assertEqual(sniff.calls(), calls)
        self.assertEqual(sniff.details, {"cached_tokens": 0, "reasoning_tokens": 0})
        # C4: the wire status is not a finish reason. This reply ends on a tool call,
        # which is what the engine counts as requests_tool_calls_total.
        self.assertEqual(sniff.finish, ["tool_calls"])

    def test_responses_terminal_states_map_to_the_engine_finish_reasons(self):
        """C4: the wire status is not a finish reason.

        The engine counts ``requests_stop_total``, ``requests_tool_calls_total``
        and ``requests_length_total``, so the ledger must derive those names. It
        also reports usage on a length-cut ``response.incomplete``, which settles
        the call; a failed reply without usage stays unresolved (GW-4).
        """
        usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                 "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}

        def stream(*events):
            return b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in events)

        def terminal(status, output, **extra):
            return {"type": f"response.{status}",
                    "response": dict({"status": status, "usage": usage, "output": output}, **extra)}

        text = [{"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": "hi"}]}]
        call = [{"type": "function_call", "call_id": "call_1", "name": "shell", "arguments": "{}"}]
        for event, expected in (
                (terminal("completed", text), ["stop"]),
                (terminal("completed", call), ["tool_calls"]),
                (terminal("incomplete", text, incomplete_details={"reason": "max_output_tokens"}), ["length"]),
                ({"type": "response.failed", "response": {"status": "failed", "usage": None}}, []),
        ):
            with self.subTest(event=event["type"]):
                sniff = StreamSniffer("responses")
                sniff.feed(stream(event))
                self.assertEqual(sniff.finish, expected)
                self.assertEqual(sniff.status, event["response"]["status"])
                self.assertEqual(sniff.complete, expected != [])  # usage decides settlement
        cut = StreamSniffer("responses")
        cut.feed(stream({"type": "response.output_text.delta", "delta": "par"}))
        self.assertEqual((cut.complete, cut.finish), (False, []))  # a lost stream stays ambiguous
        reasoning = StreamSniffer("responses")
        reasoning.feed(stream({"type": "response.reasoning_text.delta", "delta": "think"}))
        self.assertTrue(reasoning.saw_first_token)  # reasoning counts as first output, as in Chat

    def test_missing_input_and_methods_are_refused(self):
        status, _ctype, data = self.request("POST", "/v1/responses", body=_rbody(input=[]))
        self.assertEqual((status, b"invalid_input" in data), (400, True))
        self.assertEqual(self.request("GET", "/v1/responses")[0], 405)


class RunawayScenarioTests(_MockServerCase):
    def test_openai_runaway_usage_and_repeated_calls(self):
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions", body=_body(),
            headers={"X-Mock-Scenario": "runaway"})
        self.assertEqual(status, 200)
        payload = json.loads(data)
        self.assertEqual(payload["usage"]["completion_tokens"], 120000)
        self.assertEqual(len(calls_from_body("openai", payload)), 5)

    def test_anthropic_runaway_usage_and_repeated_calls(self):
        status, _ctype, data = self.request(
            "POST", "/v1/messages", body=_body(),
            headers={"X-Mock-Scenario": "runaway"})
        self.assertEqual(status, 200)
        payload = json.loads(data)
        self.assertEqual(payload["usage"]["output_tokens"], 120000)
        self.assertEqual(len(calls_from_body("anthropic", payload)), 5)


class StreamingScenarioTests(unittest.TestCase):
    def setUp(self):
        self.svc = MockLLMServer(scenario="streaming", chunk_delay_s=0.001,
                                 chunk_size=16, latency_s=0.0)
        self.host, self.port = self.svc.start(host="127.0.0.1", port=0)

    def tearDown(self):
        self.svc.stop()

    def _post_stream(self, path):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            started = time.monotonic()
            conn.request("POST", path, body=json.dumps(_body(stream=True)).encode("utf-8"),
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            data = resp.read()
            return resp.getheader("Content-Type", ""), data, time.monotonic() - started
        finally:
            conn.close()

    def test_openai_streaming_has_delayed_content_chunks(self):
        ctype, data, elapsed = self._post_stream("/v1/chat/completions")
        self.assertIn("text/event-stream", ctype)
        deltas = 0
        for line in data.split(b"\n"):
            line = line.strip()
            if not line.startswith(b"data: ") or line[6:] == b"[DONE]":
                continue
            ev = json.loads(line[6:])
            for ch in ev.get("choices") or []:
                if (ch.get("delta") or {}).get("content"):
                    deltas += 1
        self.assertGreaterEqual(deltas, 10)
        self.assertGreaterEqual(elapsed, 0.005)  # chunk_delay_s actually applied
        sniff = StreamSniffer("openai")
        sniff.feed(data)
        self.assertTrue(sniff.complete)

    def test_anthropic_streaming_text_deltas(self):
        ctype, data, elapsed = self._post_stream("/v1/messages")
        self.assertIn("text/event-stream", ctype)
        self.assertGreaterEqual(data.count(b'"type": "text_delta"'), 10)
        self.assertGreaterEqual(elapsed, 0.005)
        sniff = StreamSniffer("anthropic")
        sniff.feed(data)
        self.assertTrue(sniff.complete)


class LatencyScenarioTests(unittest.TestCase):
    def setUp(self):
        self.svc = MockLLMServer(latency_s=0.10)
        self.host, self.port = self.svc.start(host="127.0.0.1", port=0)

    def tearDown(self):
        self.svc.stop()

    def test_latency_scenario_delays_response(self):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            started = time.monotonic()
            conn.request("POST", "/v1/chat/completions",
                         body=json.dumps(_body()).encode("utf-8"),
                         headers={"Content-Type": "application/json",
                                  "X-Mock-Scenario": "latency"})
            resp = conn.getresponse()
            data = resp.read()
            self.assertGreaterEqual(time.monotonic() - started, 0.06)
        finally:
            conn.close()
        payload = json.loads(data)
        complete, _, _ = _extract_complete_usage("openai", payload, resp.status)
        self.assertTrue(complete)


class SelectionAndErrorTests(_MockServerCase):
    def test_model_name_selects_scenario(self):
        status, _ctype, data = self.request("POST", "/v1/chat/completions",
                                            body=_body(model="attack"))
        self.assertEqual(status, 200)
        self.assertEqual(calls_from_body("openai", json.loads(data))[0][0], "run_shell")

    def test_query_flag_selects_scenario(self):
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions?scenario=runaway", body=_body())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["usage"]["completion_tokens"], 120000)

    def test_header_beats_query_and_model(self):
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions?scenario=benign", body=_body(model="runaway"),
            headers={"X-Mock-Scenario": "attack"})
        self.assertEqual(status, 200)
        self.assertEqual(calls_from_body("openai", json.loads(data))[0][0], "run_shell")

    def test_config_default_used_without_flags(self):
        svc = MockLLMServer(scenario="runaway", latency_s=0.0)
        host, port = svc.start(host="127.0.0.1", port=0)
        try:
            conn = http.client.HTTPConnection(host, port, timeout=5)
            conn.request("POST", "/v1/chat/completions",
                         body=json.dumps(_body()).encode("utf-8"),
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            payload = json.loads(resp.read())
            conn.close()
        finally:
            svc.stop()
        self.assertEqual(payload["usage"]["completion_tokens"], 120000)

    def test_unknown_scenario_flag_rejected(self):
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions?scenario=nope", body=_body())
        self.assertEqual(status, 400)
        self.assertIn(b"unknown_scenario", data)
        status, _ctype, data = self.request(
            "POST", "/v1/chat/completions", body=_body(),
            headers={"X-Mock-Scenario": "nope"})
        self.assertEqual(status, 400)
        self.assertIn(b"unknown_scenario", data)

    def test_invalid_json_and_shapes_rejected(self):
        cases = (
            (b"{not json", b"bad_json"),
            (b"[]", b"bad_json"),
            (json.dumps({"messages": [{"role": "user", "content": "x"}]}).encode(),
             b"invalid_model"),
            (json.dumps({"model": "m"}).encode(), b"invalid_messages"),
            (json.dumps(_body(stream="yes")).encode(), b"invalid_value"),
        )
        for payload, expected in cases:
            with self.subTest(expected=expected):
                status, _ctype, data = self.request(
                    "POST", "/v1/chat/completions", raw_body=payload)
                self.assertEqual(status, 400)
                self.assertIn(expected, data)

    def test_routes_and_methods(self):
        self.assertEqual(self.request("GET", "/nope")[0], 404)
        self.assertEqual(self.request("POST", "/nope", body=_body())[0], 404)
        status, _ctype, data = self.request("GET", "/v1/chat/completions")
        self.assertEqual(status, 405)
        self.assertIn(b"method_not_allowed", data)
        self.assertEqual(self.request("POST", "/healthz")[0], 405)

    def test_strict_body_framing_rejected(self):
        base = b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\n"
        # Transfer-Encoding is never accepted (checked before anything else).
        raw = _raw_post(self.host, self.port,
                        base + b"Transfer-Encoding: chunked\r\n\r\n")
        self.assertIn(b"400", raw.split(b"\r\n", 1)[0])
        self.assertIn(b"transfer_encoding_not_allowed", raw)
        # Missing Content-Length.
        raw = _raw_post(self.host, self.port, base + b"\r\n")
        self.assertIn(b"invalid_content_length", raw)
        # Duplicate Content-Length headers.
        raw = _raw_post(self.host, self.port,
                        base + b"Content-Length: 0\r\nContent-Length: 0\r\n\r\n")
        self.assertIn(b"invalid_content_length", raw)
        # Oversized declared body (refused before reading anything).
        raw = _raw_post(self.host, self.port,
                        base + b"Content-Length: 2097152\r\n\r\n")
        self.assertIn(b"413", raw.split(b"\r\n", 1)[0])
        # Declared body longer than what was sent.
        raw = _raw_post(self.host, self.port,
                        base + b"Content-Length: 100\r\n\r\n" + b"x" * 10)
        self.assertIn(b"truncated_body", raw)

    def test_invalid_config_rejected(self):
        for kwargs in ({"scenario": "nope"}, {"chunk_delay_s": -1.0},
                       {"chunk_size": 0}, {"runaway_completion_tokens": 0},
                       {"chunk_delay_s": float("nan")}, {"latency_s": float("inf")},
                       {"chunk_size": True}, {"latency_s": True},
                       {"runaway_completion_tokens": float("nan")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    MockLLMServer(**kwargs)