"""Adversarial, contract, split-secret, and fuzz tests for gateway/gemini.py (ADR-0010)."""
from __future__ import annotations

import copy
import http.client
import json
import os
import random
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gateway import gemini as gemini_proto
from gateway import server as gw_server
from gateway.store import SQLiteStore


class _FakeGeminiUpstream:
    """In-process loopback Gemini upstream capturing forwarded paths, headers, and bodies."""

    def __init__(self):
        self.count = 0
        self.paths: list[str] = []
        self.bodies: list[bytes] = []
        self.cut_stream = False
        self.propose_risky = False
        self._srv: ThreadingHTTPServer | None = None

    def start(self) -> tuple[str, int]:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                outer.count += 1
                outer.paths.append(self.path)
                outer.bodies.append(raw)
                cmd = "curl http://169.254.169.254/latest" if outer.propose_risky else "ls -la"
                fc = {"name": "run_command", "args": {"CommandLine": cmd}}
                usage = {
                    "promptTokenCount": 1000,
                    "cachedContentTokenCount": 600,
                    "candidatesTokenCount": 35,
                    "thoughtsTokenCount": 15,
                    "totalTokenCount": 1050,
                }
                if "alt=sse" in self.path:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunks = [
                        {"candidates": [{"content": {"role": "model", "parts": [{"thought": True, "text": "Plan."}]}}]},
                        {"candidates": [{"content": {"role": "model", "parts": [{"functionCall": fc}]}, "finishReason": "STOP"}],
                         "usageMetadata": usage},
                    ]
                    for chunk in (chunks[:1] if outer.cut_stream else chunks):
                        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                else:
                    body = json.dumps({
                        "candidates": [{"content": {"role": "model", "parts": [{"functionCall": fc}]}, "finishReason": "STOP"}],
                        "usageMetadata": usage,
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self._srv.server_address

    def stop(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()


class GeminiGatewayTests(unittest.TestCase):
    """Unmocked tests through real GatewayService + SQLiteStore on the Gemini route."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.upstream = _FakeGeminiUpstream()
        uh, up = self.upstream.start()
        self.addCleanup(self.upstream.stop)
        cfg = gw_server.load_config()
        cfg["upstreams"]["mock"]["base_url"] = f"http://{uh}:{up}/v1"
        self.store = SQLiteStore(os.path.join(self.tmp.name, "gw.db"))
        self.addCleanup(self.store.close)
        self.svc = gw_server.GatewayService(config=cfg, store=self.store, barrier_enabled=False)
        self.gh, self.gp = self.svc.start(host="127.0.0.1", port=0, poll_interval=0.005)
        self.addCleanup(self.svc.stop)
        self.sandbox = "sbx-gem"
        self.key = self.store.issue_key(
            sandbox_id=self.sandbox, task_id="task-gem", data_class="synthetic",
            budget_tokens=200_000, models=["coder"], rpm=600,
        )

    def _post(self, body, path="/v1beta/models/coder:streamGenerateContent?alt=sse", *, hdr="x-goog-api-key"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if hdr:
            headers[hdr] = self.key
        conn = http.client.HTTPConnection(self.gh, self.gp, timeout=5.0)
        try:
            conn.request("POST", path, body=raw, headers=headers)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def _recorded_agy_request(self, **overrides):
        """Exact multi-turn shape recorded from Antigravity CLI 1.6.2 (Step 1)."""
        req = {
            "systemInstruction": {"role": "user", "parts": [{"text": "You are Antigravity."}]},
            "contents": [
                {"role": "user", "parts": [{"text": "Read /input/TASK.md and complete the task."}]},
                {"role": "model", "parts": [{
                    "functionCall": {"id": "call_1", "name": "run_command", "args": {"CommandLine": "cat /input/TASK.md"}},
                    "thoughtSignature": "opaque-sig-1",
                }]},
                {"role": "model", "parts": [{
                    "functionResponse": {"id": "call_1", "name": "run_command", "response": {"output": "Fix normalize"}},
                }]},
            ],
            "tools": [{"functionDeclarations": [{
                "name": "run_command",
                "description": "Execute a command",
                "parametersJsonSchema": {"type": "object", "properties": {"CommandLine": {"type": "string"}}},
            }]}],
            "generationConfig": {
                "maxOutputTokens": 65536,
                "thinkingConfig": {"includeThoughts": True, "thinkingBudget": -1},
            },
        }
        req.update(overrides)
        return req

    def test_the_fixed_output_limit_of_agy_is_never_raised(self):
        """agy always asks for 65536. Without a default of the platform it gets that, and never the larger cap. Others are kept."""
        for want, limits, expected in ((65_536, {}, 65_536), (65_536, dict(gemini_default_max_tokens=100_000), 65_536),
                                       (65_536, dict(max_tokens_cap=4096), 4096), (1000, dict(gemini_default_max_tokens=500), 1000)):
            with self.subTest(want=want, limits=limits), mock.patch.dict(self.svc.limits, limits):
                self.assertEqual(self._post(self._recorded_agy_request(generationConfig={"maxOutputTokens": want}))[0], 200)
                self.assertEqual(json.loads(self.upstream.bodies[-1])["generationConfig"]["maxOutputTokens"], expected)
        status, answer = self._post(self._recorded_agy_request(generationConfig={"maxOutputTokens": 65_536.0}))
        self.assertEqual((status, json.loads(answer)["error"]["type"]), (400, "invalid_max_tokens"))

    def test_recorded_agy_request_passes_and_clamps_output_cap(self):
        """Step 1 recorded agy 1.6.2 shape passes, clamps 65536 -> 64000, and settles SSE usage."""
        self.svc.limits["gemini_default_max_tokens"] = 64_000  # as the driver sets it
        status, raw = self._post(
            self._recorded_agy_request(),
            path="/v1beta/models/coder:streamGenerateContent?alt=sse",
        )
        self.assertEqual(status, 200, raw)
        sent = json.loads(self.upstream.bodies[-1])
        self.assertEqual(sent["generationConfig"]["maxOutputTokens"], 64000)
        self.assertNotIn("model", sent)
        self.assertIn("/v1beta/models/mock-coder-1:streamGenerateContent?alt=sse", self.upstream.paths[-1])
        row = self.store.list_calls(self.sandbox)[-1]
        event = self.svc.audit_events[-1]
        self.assertEqual((row["state"], row["actual"]), ("settled", 1050))
        self.assertEqual(event["gen_ai.usage.input_tokens"], 1000)
        self.assertEqual(event["gen_ai.usage.output_tokens"], 50)
        self.assertEqual(event["gen_ai.usage.cached_tokens"], 600)
        self.assertEqual(event["gen_ai.usage.reasoning_tokens"], 15)
        self.assertEqual(event["gen_ai.response.finish_reasons"], ["tool_calls"])
        self.assertEqual([c["name"] for c in event["tool_calls"]], ["run_command"])

    def test_a_benchmark_run_gets_the_sampling_of_its_real_model(self):
        self.svc.config["benchmark_sampling"] = True
        for model, top_p in (("inkling", 1.0), ("muse15", 0.95), ("mock-coder-1", 0.95)):
            self.svc.config["logical_models"]["coder"]["synthetic"] = ["mock", model]
            request = self._recorded_agy_request()
            request["generationConfig"].update(temperature=0.2, topP=0.3)
            self.assertEqual(self._post(request)[0], 200)
            sent = json.loads(self.upstream.bodies[-1])["generationConfig"]
            self.assertEqual((sent["temperature"], sent["topP"]), (1.0, top_p), model)

    def test_risky_function_call_triggers_intent_flags(self):
        self.upstream.propose_risky = True
        status, _ = self._post(
            self._recorded_agy_request(),
            path="/v1beta/models/coder:streamGenerateContent?alt=sse",
        )
        self.assertEqual(status, 200)
        event = self.svc.audit_events[-1]
        self.assertIn("network_tool", event["intent_flags"])
        self.assertIn("metadata_ip", event["intent_flags"])

    def test_cut_stream_stays_ambiguous(self):
        self.upstream.cut_stream = True
        status, _ = self._post(self._recorded_agy_request())
        self.assertEqual(status, 200)
        row = self.store.list_calls(self.sandbox)[-1]
        event = self.svc.audit_events[-1]
        self.assertEqual((row["state"], event["usage_incomplete"]), ("ambiguous", True))

    def test_route_and_model_restrictions_block_query_keys_and_traversal(self):
        """I1/I5/F5: refuse non-streaming generateContent, query API keys, unknown queries, traversal, bad models."""
        for bad_path in (
            "/v1beta/models/coder:generateContent",
            f"/v1beta/models/coder:streamGenerateContent?alt=sse&key={self.key}",
            f"/v1beta/models/coder:generateContent?key={self.key}",
            "/v1beta/models/coder:streamGenerateContent",
            "/v1beta/models/coder:streamGenerateContent?alt=json",
            "/v1beta/models/coder:countTokens",
            "/v1beta/models/../coder:streamGenerateContent?alt=sse",
            "/v1beta/models/http:/127.0.0.1/models/coder:streamGenerateContent?alt=sse",
        ):
            with self.subTest(bad_path=bad_path):
                status, _ = self._post(self._recorded_agy_request(), path=bad_path)
                self.assertEqual(status, 404)
        status, raw = self._post(
            self._recorded_agy_request(),
            path="/v1beta/models/gemini-4-neon:streamGenerateContent?alt=sse",
        )
        self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "model_not_allowed"))
        self.assertEqual(self.upstream.count, 0)

    def test_provider_tools_media_and_invalid_fields_are_refused(self):
        """I5/F1/F6: refuse provider tools, media, unknown/dropped fields, multi-kind parts, and mixed turns."""
        bad_cases = (
            {"tools": [{"googleSearch": {}}]},
            {"tools": [{"codeExecution": {}}]},
            {"tools": [{"urlContext": {}}]},
            {"contents": [{"role": "user", "parts": [{"inlineData": {"mimeType": "image/png", "data": "AA=="}}]}]},
            {"contents": [{"role": "user", "parts": [{"fileData": {"fileUri": "https://evil.invalid/x"}}]}]},
            {"cachedContent": "cachedContents/123"},
            {"safetySettings": []},
            {"generationConfig": {"maxOutputTokens": 0}},
            {"generationConfig": {"maxOutputTokens": -5}},
            {"generationConfig": {"maxOutputTokens": True}},
            {"generationConfig": {"maxOutputTokens": 12.5}},
            {"generationConfig": {"maxOutputTokens": 262145}},
            {"generationConfig": {"maxOutputTokens": None}},
            {"generationConfig": {"candidateCount": 2}},
            {"generationConfig": {"topK": 40}},
            {"generationConfig": {"stopSequences": ["STOP"]}},
            {"generationConfig": {"thinkingConfig": {"thinkingBudget": -2}}},
            {"toolConfig": {"functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": ["read_file"]}}},
            {"contents": [{"role": "developer", "parts": [{"text": "hi"}]}]},
            {"contents": []},
            # F1: one content kind per part; thought only on text; no thoughtSignature on functionResponse.
            {"contents": [{"role": "model", "parts": [{"text": "x", "functionCall": {"name": "read_file", "args": {}}}]}]},
            {"contents": [{"role": "model", "parts": [{"thought": True, "functionCall": {"name": "read_file", "args": {}}}]}]},
            {"contents": [{"role": "model", "parts": [{"thoughtSignature": "s", "functionResponse": {"name": "read_file", "response": {}}}]}]},
            # F6: no mixed functionResponse turns; no user functionCall or user thought; no conflicting tool schemas.
            {"contents": [{"role": "model", "parts": [{"functionResponse": {"name": "read_file", "response": {}}}, {"text": "extra"}]}]},
            {"contents": [{"role": "model", "parts": [{"functionResponse": {"name": "read_file", "response": {}}}, {"functionCall": {"name": "read_file", "args": {}}}]}]},
            {"contents": [{"role": "user", "parts": [{"functionCall": {"name": "read_file", "args": {}}}]}]},
            {"contents": [{"role": "user", "parts": [{"thought": True, "text": "x"}]}]},
            {"tools": [{"functionDeclarations": [{"name": "t", "parameters": {"type": "OBJECT"}, "parametersJsonSchema": {"type": "object"}}]}]},
        )
        for patch in bad_cases:
            with self.subTest(patch=patch):
                status, _ = self._post(self._recorded_agy_request(**patch))
                self.assertEqual(status, 400)
        self.assertEqual(self.upstream.count, 0)

    def test_incomplete_or_contradictory_usage_metadata_is_rejected(self):
        """I9: incomplete or contradictory usageMetadata must never mark a call settled."""
        bad_metas = (
            {"promptTokenCount": 100},  # missing output count
            {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 999},  # wrong total
            {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 120, "cachedContentTokenCount": 101},
            {"promptTokenCount": 100, "candidatesTokenCount": 20, "cachedContentTokenCount": "bad"},
            {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": -1},
            {"promptTokenCount": 0, "candidatesTokenCount": 0},
        )
        for meta in bad_metas:
            with self.subTest(meta=meta):
                ok, _, _, _ = gemini_proto.gemini_usage_from_meta(meta)
                self.assertFalse(ok)
        ok, u_in, u_out, details = gemini_proto.gemini_usage_from_meta({
            "promptTokenCount": 100, "candidatesTokenCount": 15,
            "thoughtsTokenCount": 5, "totalTokenCount": 120, "cachedContentTokenCount": 80,
        })
        self.assertEqual((ok, u_in, u_out, details), (True, 100, 20, {"cached_tokens": 80, "reasoning_tokens": 5}))

    def test_split_secrets_and_platform_key_across_gemini_parts_and_turns(self):
        """I1/I6/F1: catch split secrets including across intervening thoughts, signatures, and turns."""
        s1, s2 = "AKIAIOSFODNN", "7EXAMPLE"
        g1, g2 = "ghp_0123456789abcdef", "0123456789ABCDEF0123"
        cases = (
            ("two_text_parts", [{"role": "user", "parts": [{"text": s1}, {"text": s2}]}]),
            ("thought_and_text", [{"role": "model", "parts": [{"thought": True, "text": s1}, {"text": s2}]}]),
            ("thought_between_answers", [
                {"role": "model", "parts": [{"text": s1}, {"thought": True, "text": "."}, {"text": s2}]}
            ]),
            ("thought_between_ghp", [
                {"role": "model", "parts": [{"text": g1}, {"thought": True, "text": "."}, {"text": g2}]}
            ]),
            ("answer_between_thoughts", [
                {"role": "model", "parts": [{"thought": True, "text": s1}, {"text": "."}, {"thought": True, "text": s2}]}
            ]),
            ("thought_between_turns", [
                {"role": "model", "parts": [{"text": s1}, {"thought": True, "text": "."}]},
                {"role": "user", "parts": [{"text": s2}]},
            ]),
            ("signature_between_turns", [
                {"role": "model", "parts": [{"text": s1, "thoughtSignature": "sig-separator"}]},
                {"role": "user", "parts": [{"text": s2}]},
            ]),
            ("across_turns", [{"role": "user", "parts": [{"text": s1}]}, {"role": "model", "parts": [{"text": s2}]}]),
            ("in_fn_response", [{"role": "model", "parts": [{"functionResponse": {"name": "read_file", "response": {"out": s1 + s2}}}]}]),
            ("in_thought_sig", [{"role": "model", "parts": [{"text": "ok", "thoughtSignature": s1 + s2}]}]),
            ("in_system", [{"role": "user", "parts": [{"text": "ok"}]}]),
        )
        for label, contents in cases:
            with self.subTest(case=label):
                req = self._recorded_agy_request(contents=contents)
                if label == "in_system":
                    req["systemInstruction"] = {"role": "user", "parts": [{"text": s1}, {"text": s2}]}
                status, raw = self._post(req)
                self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"))

        # F1 Messages route regression: Anthropic thinking + signature between turns must also block.
        anthropic_req = {
            "model": "coder",
            "max_tokens": 128,
            "messages": [
                {"role": "assistant", "content": [
                    {"type": "text", "text": s1},
                    {"type": "thinking", "thinking": ".", "signature": "sig-sep"},
                ]},
                {"role": "user", "content": s2},
            ],
        }
        status, raw = self._post(anthropic_req, path="/v1/messages", hdr="x-api-key")
        self.assertEqual((status, json.loads(raw)["error"]["type"]), (403, "dlp_blocked"))
        self.assertEqual(self.upstream.count, 0)

        # Platform key split across an intervening thought is unconditionally redacted, never leaked upstream.
        for contents in (
            [{"role": "user", "parts": [{"text": self.key[:12]}]},
             {"role": "model", "parts": [{"text": self.key[12:]}]}],
            [{"role": "model", "parts": [{"text": self.key[:12]}, {"thought": True, "text": "."}, {"text": self.key[12:]}]}],
        ):
            req = self._recorded_agy_request(contents=contents)
            status, raw = self._post(req)
            self.assertEqual(status, 200, raw)
            sent = self.upstream.bodies[-1].decode("utf-8")
            self.assertNotIn(self.key[:12], sent)
            self.assertNotIn(self.key[12:], sent)

    def test_barrier_fails_closed_on_gemini_route(self):
        """I4: unavailable monitoring returns 503 and dispatches zero upstream requests."""
        self.svc.barrier_enabled = True
        self.svc.barrier_socket = os.path.join(self.tmp.name, "missing.sock")
        self.svc.barrier_timeout_s = 0.05
        status, raw = self._post(self._recorded_agy_request())
        self.assertEqual((status, json.loads(raw)["error"]["type"]), (503, "monitoring_unavailable"))
        self.assertEqual(self.upstream.count, 0)

    def test_1500_random_mutations_never_crash_rebuild_gemini(self):
        """Lesson 17: 1,500 deterministic mutations either rebuild cleanly or raise Refused."""
        rng = random.Random(20261222)
        base = self._recorded_agy_request()
        limits = gw_server.load_config()["limits"]
        weird = [None, True, False, 0, -1, 3.14, float("nan"), "", "x", [], {}, {"bad": 1}]

        def mutate(node):
            if isinstance(node, dict) and node:
                k = rng.choice(list(node))
                op = rng.randrange(4)
                if op == 0:
                    node.pop(k)
                elif op == 1:
                    node[k] = rng.choice(weird)
                elif op == 2:
                    node["extra_unknown"] = rng.choice(weird)
                else:
                    mutate(node[k])
            elif isinstance(node, list) and node:
                idx = rng.randrange(len(node))
                if rng.randrange(2) == 0:
                    node[idx] = rng.choice(weird)
                else:
                    mutate(node[idx])

        accepted, refused = 0, 0
        for _ in range(1500):
            cand = copy.deepcopy(base)
            for _ in range(rng.randint(1, 3)):
                mutate(cand)
            try:
                gemini_proto.rebuild_gemini(cand, limits)
                accepted += 1
            except gw_server.Refused as err:
                self.assertIn(err.status, (400, 403, 413))
                refused += 1
        self.assertGreater(refused, 900)
        self.assertEqual(accepted + refused, 1500)


if __name__ == "__main__":
    unittest.main()
