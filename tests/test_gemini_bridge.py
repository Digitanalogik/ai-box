"""Unit and unmocked end-to-end tests for tools/gemini_bridge.py (ADR-0010)."""
from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gateway import server as gw_server
from gateway.store import SQLiteStore
from mockllm.mock_llm import MockLLMServer
from tools import m2_d1_spike as spike
from tools.gemini_bridge import ChatToGeminiStream, gemini_request_to_chat


class GeminiBridgeTests(unittest.TestCase):
    """Verify Gemini <-> Chat request and SSE stream translation + unmocked gateway settlement."""

    def _agy_body(self) -> bytes:
        return json.dumps({
            "systemInstruction": {"role": "user", "parts": [{"text": "System guide."}]},
            "contents": [
                {"role": "user", "parts": [{"text": "Fix S1."}]},
                {"role": "model", "parts": [
                    {"thought": True, "text": "Inspect first."},
                    {"functionCall": {"id": "fc_1", "name": "run_command", "args": {"CommandLine": "ls"}}},
                ]},
                # Real agy 1.6.2 emits functionResponse inside a role="model" turn.
                {"role": "model", "parts": [
                    {"functionResponse": {"id": "fc_1", "name": "run_command", "response": {"output": "a.py"}}},
                ]},
            ],
            "tools": [{"functionDeclarations": [
                {"name": "run_command", "description": "Run shell",
                 "parametersJsonSchema": {"type": "object", "properties": {"CommandLine": {"type": "string"}}}},
                {"name": "legacy_tool", "description": "Old schema",
                 "parameters": {"type": "OBJECT", "properties": {"path": {"type": "STRING"}}}},
            ]}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "generationConfig": {"maxOutputTokens": 65536, "thinkingConfig": {"includeThoughts": True, "thinkingBudget": -1}},
        }).encode("utf-8")

    def test_request_translation_handles_agy_model_role_tool_response_and_pins_limits(self):
        limits = gw_server.load_config()["limits"]
        encoded, reserve, stream = gemini_request_to_chat(self._agy_body(), limits, model="qwen4", reasoning="low")
        self.assertTrue(stream)
        self.assertGreater(reserve, 32000)
        chat = json.loads(encoded)
        self.assertEqual(chat["model"], "qwen4")
        self.assertEqual(chat["max_tokens"], 32000)
        self.assertEqual(chat["temperature"], 1.0)
        self.assertEqual(chat["top_p"], 0.95)
        self.assertEqual(chat["reasoning_effort"], "low")
        self.assertEqual(chat["stream_options"], {"include_usage": True})
        self.assertEqual(chat["tool_choice"], "auto")
        self.assertEqual([m["role"] for m in chat["messages"]], ["system", "user", "assistant", "tool"])
        self.assertEqual(chat["messages"][2]["reasoning_content"], "Inspect first.")
        self.assertEqual(chat["messages"][2]["tool_calls"][0]["id"], "fc_1")
        self.assertEqual(chat["messages"][3]["tool_call_id"], "fc_1")
        self.assertEqual(chat["tools"][1]["function"]["parameters"]["type"], "object")
        self.assertEqual(chat["tools"][1]["function"]["parameters"]["properties"]["path"]["type"], "string")

    def test_request_translation_refuses_secrets_on_host(self):
        limits = gw_server.load_config()["limits"]
        raw = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": "AKIA"}, {"text": "IOSFODNN7EXAMPLE"}]}],
        }).encode("utf-8")
        with self.assertRaisesRegex(ValueError, "host content check failed"):
            gemini_request_to_chat(raw, limits, model="qwen4")

    def test_stream_translation_reconciles_tokens_tools_and_cut_streams(self):
        events = [
            {"choices": [{"index": 0, "delta": {"reasoning_content": "Thinking."}}]},
            {"choices": [{"index": 0, "delta": {"content": "Running command."}}]},
            {"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": 0, "id": "call_0", "type": "function", "function": {"name": "run_command", "arguments": '{"CommandLine":'}},
            ]}}]},
            {"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": '"echo ok"}'}}
            ]}}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
            {"choices": [], "usage": {
                "prompt_tokens": 500, "completion_tokens": 80, "total_tokens": 580,
                "prompt_tokens_details": {"cached_tokens": 300},
                "completion_tokens_details": {"reasoning_tokens": 20},
            }},
        ]
        tr = ChatToGeminiStream()
        sniff = gw_server.StreamSniffer("gemini")
        for ev in events:
            for chunk in tr.feed(f"data: {json.dumps(ev)}\n\n".encode("utf-8")):
                sniff.feed(chunk)
        # Before finish(), a cut stream is NOT complete (I9).
        self.assertFalse(sniff.complete)
        for chunk in tr.finish():
            sniff.feed(chunk)
        self.assertTrue(sniff.complete)
        self.assertEqual(sniff.usage, {"in": 500, "out": 80})
        self.assertEqual(sniff.details, {"cached_tokens": 300, "reasoning_tokens": 20})
        self.assertEqual(sniff.finish, ["tool_calls"])
        self.assertEqual(sniff.calls(), [("run_command", '{"CommandLine": "echo ok"}')])

    def test_malformed_or_truncated_tool_json_passes_to_client_without_abort(self):
        """F3: broken or cut-off tool arguments do not raise or trigger a platform retry."""
        for label, raw_args, finish_reason in (
            ("truncated", '{"Path": "/workspace/a', "length"),
            ("non_dict", '[1, 2, 3]', "tool_calls"),
            ("nan_value", '{"x": NaN}', "tool_calls"),
            ("duplicate_key", '{"a": 1, "a": 2}', "tool_calls"),
            ("lone_surrogate", '{"p": "\\ud800"}', "tool_calls"),
            ("raw_surrogate", '{"p": "\ud800"}', "tool_calls"),
        ):
            with self.subTest(case=label):
                tr = ChatToGeminiStream()
                sniff = gw_server.StreamSniffer("gemini")
                events = [
                    {"choices": [{"index": 0, "delta": {"tool_calls": [
                        {"index": 0, "id": "call_bad", "type": "function",
                         "function": {"name": "read_file", "arguments": raw_args}}
                    ]}}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}]},
                    {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}},
                ]
                for ev in events:
                    raw_ev = f"data: {json.dumps(ev)}\n\n".encode("utf-8", "surrogatepass")
                    for chunk in tr.feed(raw_ev):
                        sniff.feed(chunk)
                finished = tr.finish()
                for chunk in finished:
                    # Must be valid UTF-8 and strict standard JSON (no NaN/Infinity/surrogates).
                    decoded_text = chunk.decode("utf-8")
                    self.assertTrue(decoded_text.startswith("data: "))
                    gw_server.strict_json_loads(decoded_text[6:].strip().encode("utf-8"))
                    sniff.feed(chunk)
                self.assertTrue(sniff.complete)
                self.assertEqual(sniff.usage, {"in": 100, "out": 20})
                self.assertEqual(sniff.calls()[0][0], "read_file")
                self.assertIn("_malformed_json_arguments", sniff.calls()[0][1])

    def test_unmocked_end_to_end_gateway_bridge_and_mock_llm_settle_identically(self):
        """Unmocked cross-module proof: Gemini req -> GatewayService -> Bridge -> MockLLMServer -> Gemini SSE."""
        with tempfile.TemporaryDirectory() as tmp:
            mock_srv = MockLLMServer(scenario="streaming", latency_s=0.0)
            mh, mp = mock_srv.start(host="127.0.0.1", port=0)
            self.addCleanup(mock_srv.stop)
            limits = gw_server.load_config()["limits"]

            # Local HTTP bridge standing in for the host relay leg.
            bridge_usage: list[dict] = []
            outer = self

            class Bridge(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass

                def do_POST(self):
                    raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                    chat_body, _, _ = gemini_request_to_chat(raw, limits, model="mock-coder-1")
                    conn = http.client.HTTPConnection(mh, mp, timeout=5.0)
                    try:
                        conn.request("POST", "/v1/chat/completions", body=chat_body,
                                     headers={"Content-Type": "application/json"})
                        resp = conn.getresponse()
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        tr = ChatToGeminiStream()
                        host_sniff = gw_server.StreamSniffer("openai")
                        while part := resp.read1(4096):
                            host_sniff.feed(part)
                            for out in tr.feed(part):
                                self.wfile.write(out)
                                self.wfile.flush()
                        outer.assertTrue(host_sniff.complete)
                        bridge_usage.append(dict(host_sniff.usage))
                        for out in tr.finish():
                            self.wfile.write(out)
                            self.wfile.flush()
                    finally:
                        conn.close()

            bsrv = ThreadingHTTPServer(("127.0.0.1", 0), Bridge)
            threading.Thread(target=bsrv.serve_forever, daemon=True).start()
            self.addCleanup(bsrv.shutdown)
            self.addCleanup(bsrv.server_close)
            bh, bp = bsrv.server_address

            cfg = gw_server.load_config()
            cfg["upstreams"]["mock"]["base_url"] = f"http://{bh}:{bp}/v1"
            store = SQLiteStore(os.path.join(tmp, "gw.db"))
            self.addCleanup(store.close)
            gw = gw_server.GatewayService(config=cfg, store=store, barrier_enabled=False)
            gh, gp = gw.start(host="127.0.0.1", port=0, poll_interval=0.005)
            self.addCleanup(gw.stop)
            key = store.issue_key(sandbox_id="sbx-e2e", task_id="t-e2e", data_class="synthetic",
                                  budget_tokens=200_000, models=["coder"], rpm=60)

            conn = http.client.HTTPConnection(gh, gp, timeout=5.0)
            try:
                conn.request("POST", "/v1beta/models/coder:streamGenerateContent?alt=sse",
                             body=self._agy_body(),
                             headers={"x-goog-api-key": key, "Content-Type": "application/json"})
                resp = conn.getresponse()
                payload = resp.read()
                self.assertEqual(resp.status, 200, payload)
            finally:
                conn.close()

            row = store.list_calls("sbx-e2e")[-1]
            ev = gw.audit_events[-1]
            self.assertEqual(row["state"], "settled")
            self.assertEqual(len(bridge_usage), 1)
            self.assertEqual(ev["gen_ai.usage.input_tokens"], bridge_usage[0]["in"])
            self.assertEqual(ev["gen_ai.usage.output_tokens"], bridge_usage[0]["out"])
            self.assertEqual(row["actual"], bridge_usage[0]["in"] + bridge_usage[0]["out"])
            self.assertIn("antigravity", spike.RELAY_HARNESSES)
            self.assertIn("gemini", spike.WIRES)


if __name__ == "__main__":
    unittest.main()
