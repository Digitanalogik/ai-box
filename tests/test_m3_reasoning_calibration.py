"""Offline unit tests for the M3.5 Radiance reasoning calibration CLI.

No sockets, no credentials, no real engine: a scripted fake Radiance drives the
reused counter helpers (tools.m2_d1_spike), and the HTTP layer is replaced by a fake
connection, so every spec item 4 path runs offline.
"""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from tools import m2_d1_spike, m3_reasoning_calibration as mod

USAGE_BASE = {"prompt_tokens": 11, "completion_tokens": 22,
              "prompt_tokens_details": {"cached_tokens": 3}}
# Radiance reports a near-constant reasoning count without reasoning text (l4 live
# data); the thinking-off floor is 1 token, real reasoning carries text.
USAGE_THINK = {**USAGE_BASE, "completion_tokens_details": {"reasoning_tokens": 7}}
USAGE_OFF = {**USAGE_BASE, "completion_tokens_details": {"reasoning_tokens": 1}}
REFUSAL = json.dumps({"error": {"code": "unsupported_value",
                                "message": "CANARY-REFUSAL-DETAIL reasoning_effort"}}).encode()


class FakeResponse:
    def __init__(self, status, body=b"", sse_lines=None):
        self.status, self._body = status, body
        # readline serves SSE lines; a plain JSON error body is served as one line.
        self._lines = list(sse_lines) if sse_lines is not None else ([body] if body else [])

    def read(self, amount):
        out, self._body = self._body[:amount], self._body[amount:]
        return out

    def readline(self, limit=None):
        return self._lines.pop(0) if self._lines else b""


class FakeConnection:
    """Stands in for http.client.HTTPConnection; scripts one response per POST."""
    calls, script = [], []

    def __init__(self, host, port, timeout=None):
        assert (host, port) == ("127.0.0.1", 8000), "fixed loopback target required"
        self.timeout = timeout
        self._response = None

    def request(self, method, path, body=None, headers=None):
        type(self).calls.append({"method": method, "path": path,
                                 "body": json.loads(body), "headers": headers})
        self._response = type(self).script.pop(0)(self.calls[-1])

    def getresponse(self):
        return self._response

    def close(self):
        pass


class Engine:
    """Scripted Radiance: fake /metrics, /health, model, props endpoints and counters."""

    def __init__(self):
        self.state = "resident"
        self.props_path = "/models/qwen4-35b-a3b-iq4r-v4.rad"
        self.canary = False
        self.prompt = self.generated = self.cached = self.disconnected = 0.0
        # A warm resident engine exposes the per-finished_reason series (l4 evidence);
        # _provider only deltas counters present in the before snapshot.
        self.finish = {"stop": 0}

    def radiance(self, path, key, limit=1 << 20):
        if path == "/metrics":
            lines = [f'radiance_fleet_model_resident{{model="qwen4"}} 1',
                     f'radiance_fleet_loads_total{{model="qwen4"}} 0',
                     f'vllm:prompt_tokens_total{{model_name="qwen4",engine="0"}} {self.prompt}',
                     f'vllm:generation_tokens_total{{model_name="qwen4",engine="0"}} {self.generated}',
                     f'vllm:prefix_cache_hits_total{{model_name="qwen4",engine="0"}} {self.cached}',
                     f'radiance:client_disconnect_total{{model_name="qwen4",engine="0"}} {self.disconnected}']
            lines += [f'vllm:request_success_total{{model_name="qwen4",engine="0",'
                      f'finished_reason="{r}"}} {n}' for r, n in sorted(self.finish.items())]
            return ("\n".join(lines) + "\n").encode()
        if path == "/health":
            return json.dumps({"models": {"qwen4": self.state}}).encode()
        if path == "/v1/models/qwen4":
            return json.dumps({"root": self.props_path, "max_model_len": 32768}).encode()
        if path == "/props?model=qwen4":
            return json.dumps({"model_path": self.props_path, "build_info": "radiance-2.5.0",
                               "total_slots": 2,
                               "default_generation_settings": {
                                   "n_ctx": 32768,
                                   "params": {"temperature": 0.0, "top_k": 20,
                                              "top_p": 1.0, "min_p": 0.0}}}).encode()
        return None

    def serve(self, request):
        """One served completion: advance the engine counters exactly as Radiance would.
        thinking-off cases return a small reasoning count without reasoning text;
        every other case returns real reasoning text."""
        body = request["body"]
        off = (body.get("chat_template_kwargs") or {}).get("enable_thinking") is False
        usage = USAGE_OFF if off else USAGE_THINK
        self.prompt += usage["prompt_tokens"]
        self.generated += usage["completion_tokens"]
        self.cached += usage["prompt_tokens_details"]["cached_tokens"]
        self.finish["stop"] = self.finish.get("stop", 0) + 1
        content = "CANARY-GENERATED-TEXT" if self.canary else "42"
        reasoning = ("CANARY-THINKING" if self.canary
                     else "" if off else "Think step by step.")
        message = {"role": "assistant", "content": content}
        if reasoning:
            message["reasoning_content"] = reasoning
        completion = {"id": "chatcmpl-CANARY-ID", "choices": [{"index": 0,
                                                               "finish_reason": "stop",
                                                               "message": message}],
                      "usage": usage}
        if body.get("stream"):
            delta = {"content": content}
            if reasoning:
                delta["reasoning_content"] = reasoning
            event = {"choices": [{"index": 0, "delta": delta,
                                  "finish_reason": "stop"}], "usage": usage}
            lines = [b"data: " + json.dumps(event).encode() + b"\n\n", b"data: [DONE]\n\n"]
            return FakeResponse(200, sse_lines=lines)
        return FakeResponse(200, body=json.dumps(completion).encode())


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        FakeConnection.calls, FakeConnection.script = [], []
        self.engine = Engine()
        self.key = "sk-sbx-CANARY-NOT-REAL"
        for patcher in (mock.patch.object(mod, "HTTPConnection", FakeConnection),
                        mock.patch.object(m2_d1_spike, "_radiance", self.engine.radiance),
                        mock.patch.dict(os.environ, {"AIZEN_API_KEY": self.key})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mod.main(list(argv))
        return out.getvalue()

    def run_live_expect_halt(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit):
                mod.main(["--live"])
        return json.loads(out.getvalue())

    def test_dry_run_prints_plan_without_credentials_or_network(self):
        class Exploding:
            def __init__(self, *args, **kwargs):
                raise AssertionError("dry run must not open a connection")

        with mock.patch.object(mod, "HTTPConnection", Exploding), \
                mock.patch.dict(os.environ, {}, clear=True):
            plan = json.loads(self.run_main())
        self.assertEqual(plan["mode"], "dry-run")
        self.assertEqual(plan["prompt_sha256"], mod.sha16(mod.PROMPT))
        self.assertEqual([r["id"] for r in plan["requests"]],
                         [f"{case}/{transport}" for case, _ in mod.CASES
                          for transport in mod.TRANSPORTS])
        self.assertEqual(len(plan["requests"]), 14)
        self.assertNotIn(self.key, json.dumps(plan))

    def test_plan_parameters_are_fixed_and_ordered(self):
        entries = mod.plan()
        self.assertEqual([e["id"] for e in entries],
                         [f"{case}/{t}" for case, _ in mod.CASES for t in mod.TRANSPORTS])
        efforts = [e["settings"].get("reasoning_effort") for e in entries
                   if e["case"].startswith("effort-") and e["transport"] == "json"]
        self.assertEqual(efforts, ["minimal", "low", "medium", "high"])
        for entry in entries:
            body = entry["body"]
            self.assertEqual(body["model"], "qwen4")
            self.assertEqual(body["messages"], [{"role": "user", "content": mod.PROMPT}])
            self.assertEqual((body["temperature"], body["top_p"], body["max_tokens"]),
                             (0.0, 1.0, 2048))
            case = entry["case"]
            if case.startswith("effort-"):
                self.assertEqual(set(entry["settings"]), {"reasoning_effort"})
                self.assertNotIn("chat_template_kwargs", body)
            elif case.startswith("thinking-"):
                self.assertEqual(entry["settings"],
                                 {"chat_template_kwargs": {"enable_thinking": case == "thinking-on"}})
                self.assertNotIn("reasoning_effort", body)
            else:
                self.assertEqual(entry["settings"], {})
                self.assertNotIn("reasoning_effort", body)
                self.assertNotIn("chat_template_kwargs", body)
            if entry["transport"] == "sse":
                self.assertTrue(body["stream"])
                self.assertEqual(body["stream_options"], {"include_usage": True})
            else:
                self.assertNotIn("stream", body)

    def test_live_without_key_fails_closed(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                mod.main(["--live"])
        self.assertEqual(FakeConnection.calls, [])

    def test_preflight_requires_resident_model(self):
        self.engine.state = "loading"
        with self.assertRaises(RuntimeError):
            mod.main(["--live"])
        self.assertEqual(FakeConnection.calls, [])

    def test_happy_run_records_accepted_evidence(self):
        FakeConnection.script = [self.engine.serve] * 14
        evidence = json.loads(self.run_main("--live"))
        self.assertIsNone(evidence["summary"]["halt"])
        self.assertEqual(evidence["summary"]["accepted"], 14)
        self.assertEqual([c["id"] for c in evidence["cases"]],
                         [f"{case}/{t}" for case, _ in mod.CASES for t in mod.TRANSPORTS])
        first = evidence["cases"][0]
        self.assertEqual(first["outcome"], "accepted")
        self.assertEqual(first["tokens"], {"input": 11, "cached": 3, "generated": 22,
                                           "reasoning": 7})
        self.assertEqual(first["effective_mode"], "thinking")
        self.assertEqual(first["finish_reason"], "stop")
        self.assertTrue(first["usage_check"]["settled"])
        self.assertEqual(first["counter_delta"]["generated_tokens_total"], 22.0)
        self.assertEqual(evidence["provider"]["start"]["model_file"],
                         "qwen4-35b-a3b-iq4r-v4.rad")
        self.assertEqual(evidence["provider"]["defaults"]["temperature"], 0.0)
        self.assertTrue(evidence["claims"]["provider_calibration_only"])
        # Mode calibration: only the thinking-off cases are "off"; the rest reason.
        modes = evidence["summary"]["modes"]
        self.assertEqual(modes["thinking-off/json"], "off")
        self.assertEqual(modes["thinking-off/sse"], "off")
        self.assertEqual(modes["thinking-on/json"], "thinking")
        self.assertEqual(modes["effort-high/sse"], "thinking")
        self.assertFalse(evidence["summary"]["single_verified_mode"])
        off_case = evidence["cases"][10]  # thinking-off/json
        self.assertEqual(off_case["reasoning_text_chars"], 0)
        self.assertEqual(off_case["tokens"]["reasoning"], 1)
        self.assertGreater(first["reasoning_text_chars"], 0)

    def test_rejected_setting_is_recorded_as_refusal(self):
        script = [self.engine.serve] * 14
        script[1] = lambda request: FakeResponse(400, sse_lines=[REFUSAL])
        FakeConnection.script = script
        out = self.run_main("--live")
        evidence = json.loads(out)
        self.assertIsNone(evidence["summary"]["halt"])
        self.assertEqual(evidence["summary"]["refused"],
                         [{"id": "baseline/sse", "status": 400,
                           "error_code": "unsupported_value"}])
        self.assertNotIn("CANARY-REFUSAL-DETAIL", out)
        self.assertEqual(evidence["summary"]["accepted"], 13)

    def test_json_refusal_recorded_and_series_continues(self):
        script = [self.engine.serve] * 14
        script[0] = lambda request: FakeResponse(400, body=REFUSAL)
        FakeConnection.script = script
        out = self.run_main("--live")
        evidence = json.loads(out)
        self.assertIsNone(evidence["summary"]["halt"])
        self.assertEqual(evidence["summary"]["refused"],
                         [{"id": "baseline/json", "status": 400,
                           "error_code": "unsupported_value"}])
        self.assertNotIn("CANARY-REFUSAL-DETAIL", out)
        self.assertEqual(evidence["summary"]["accepted"], 13)

    def test_sse_refusal_with_plain_json_error_body(self):
        script = [self.engine.serve] * 14
        script[1] = lambda request: FakeResponse(400, body=REFUSAL)
        FakeConnection.script = script
        evidence = json.loads(self.run_main("--live"))
        self.assertEqual(evidence["summary"]["refused"],
                         [{"id": "baseline/sse", "status": 400,
                           "error_code": "unsupported_value"}])
        self.assertEqual(evidence["summary"]["accepted"], 13)

    def test_server_error_halts(self):
        script = [self.engine.serve] * 14
        script[0] = lambda request: FakeResponse(
            503, body=json.dumps({"error": {"code": "unavailable"}}).encode())
        FakeConnection.script = script
        evidence = self.run_live_expect_halt()
        self.assertIn("server-side status", evidence["summary"]["halt"]["reason"])
        self.assertEqual(evidence["summary"]["halt"]["at"], "baseline/json")
        self.assertEqual(evidence["cases"][0]["outcome"], "invalid")
        self.assertEqual(evidence["summary"]["refused"], [])

    def test_first_length_finish_series_settles(self):
        def truncated(request):
            self.engine.prompt += USAGE_BASE["prompt_tokens"]
            self.engine.generated += 2048
            self.engine.cached += USAGE_BASE["prompt_tokens_details"]["cached_tokens"]
            # First-ever increment: the requests_length_total series did not exist yet.
            self.engine.finish["length"] = self.engine.finish.get("length", 0) + 1
            body = {"id": "chatcmpl-X",
                    "choices": [{"index": 0, "finish_reason": "length",
                                 "message": {"role": "assistant", "content": "4",
                                             "reasoning_content": "Think step by step."}}],
                    "usage": {**USAGE_BASE, "completion_tokens": 2048,
                              "completion_tokens_details": {"reasoning_tokens": 7}}}
            return FakeResponse(200, body=json.dumps(body).encode())

        script = [self.engine.serve] * 14
        script[2] = truncated
        FakeConnection.script = script
        evidence = json.loads(self.run_main("--live"))
        self.assertIsNone(evidence["summary"]["halt"])
        case = evidence["cases"][2]
        self.assertEqual(case["outcome"], "accepted")
        self.assertEqual(case["finish_reason"], "length")
        self.assertTrue(case["usage_check"]["settled"])
        self.assertEqual(case["counter_delta"]["requests_length_total"], 1.0)
        self.assertEqual(evidence["summary"]["truncated"], ["effort-minimal/json"])

    def test_missing_usage_halts_with_partial_metadata(self):
        def no_usage(request):
            body = {"id": "chatcmpl-X", "choices": [{"index": 0, "finish_reason": "stop",
                                                     "message": {"role": "assistant",
                                                                 "content": "42"}}]}
            return FakeResponse(200, body=json.dumps(body).encode())

        script = [self.engine.serve] * 14
        script[1] = no_usage
        FakeConnection.script = script
        evidence = self.run_live_expect_halt()
        self.assertIn("usage missing", evidence["summary"]["halt"]["reason"])
        self.assertEqual(evidence["summary"]["halt"]["at"], "baseline/sse")
        self.assertEqual(len(evidence["cases"]), 2)
        self.assertEqual(evidence["cases"][0]["outcome"], "accepted")
        self.assertEqual(evidence["cases"][1]["outcome"], "invalid")

    def test_interrupted_sse_halts(self):
        def cut(request):
            return FakeResponse(200, sse_lines=[
                b'data: {"choices": [{"delta": {"content": "4"}}]}\n\n'])

        script = [self.engine.serve] * 14
        script[1] = cut
        FakeConnection.script = script
        evidence = self.run_live_expect_halt()
        self.assertIn("stream incomplete", evidence["summary"]["halt"]["reason"])
        self.assertEqual(len(evidence["cases"]), 2)

    def test_counter_mismatch_halts(self):
        def silent(request):  # served, but the engine counters do not move
            body = {"id": "chatcmpl-X", "choices": [{"index": 0, "finish_reason": "stop",
                                                     "message": {"role": "assistant",
                                                                 "content": "42"}}],
                    "usage": USAGE_THINK}
            return FakeResponse(200, body=json.dumps(body).encode())

        script = [self.engine.serve] * 14
        script[2] = silent
        FakeConnection.script = script
        evidence = self.run_live_expect_halt()
        self.assertIn("counters", evidence["summary"]["halt"]["reason"])
        self.assertEqual(evidence["summary"]["halt"]["at"], "effort-minimal/json")
        mismatch = evidence["cases"][2]
        self.assertEqual(mismatch["outcome"], "invalid")
        self.assertFalse(mismatch["usage_check"]["settled"])
        self.assertEqual(evidence["summary"]["accepted"], 2)

    def test_model_change_halts(self):
        def serve_then_flip(request):
            response = self.engine.serve(request)
            if len(FakeConnection.calls) == 3:
                self.engine.props_path = "/models/other-model.rad"
            return response

        FakeConnection.script = [serve_then_flip] * 14
        evidence = self.run_live_expect_halt()
        self.assertIn("model identity changed", evidence["summary"]["halt"]["reason"])
        self.assertEqual(evidence["summary"]["halt"]["at"], "end")

    def test_evidence_is_redacted(self):
        self.engine.canary = True
        FakeConnection.script = [self.engine.serve] * 14
        out = self.run_main("--live")
        for forbidden in ("CANARY-GENERATED-TEXT", "CANARY-THINKING", "chatcmpl-CANARY-ID",
                          self.key, "Bearer", "Authorization"):
            self.assertNotIn(forbidden, out)
        evidence = json.loads(out)
        self.assertEqual(evidence["cases"][0]["tokens"]["reasoning"], 7)
        self.assertEqual(evidence["summary"]["accepted"], 14)