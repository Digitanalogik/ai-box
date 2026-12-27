"""Host-side Gemini <-> OpenAI Chat Completions translator (ADR-0010).

Allows unmodified Antigravity CLI (`agy`) speaking the Gemini Developer API
inside the NIC-less VM to run against local Radiance (2.5.0 / 2.11.0, neither
of which exposes a native Gemini route) `/v1/chat/completions` on the
workstation, with exact token and finish-reason reconciliation against
Radiance's `/metrics` counters.

Standard library only. Every function stays at <= 20 decision points (M3.32).
"""
from __future__ import annotations

import json

from gateway.gemini import rebuild_gemini
from gateway.models import MODELS
from gateway.server import scan_and_redact_body, strict_json_loads
from gateway.store import Refused

_GEMINI_TYPES = {
    "OBJECT": "object",
    "STRING": "string",
    "INTEGER": "integer",
    "NUMBER": "number",
    "BOOLEAN": "boolean",
    "ARRAY": "array",
}
_TOOL_CHOICE_MAP = {"AUTO": "auto", "ANY": "required", "NONE": "none"}


def _normalize_schema(node):
    """Convert Gemini uppercase schema types (OBJECT/STRING/...) to JSON Schema."""
    if type(node) is list:
        return [_normalize_schema(item) for item in node]
    if type(node) is not dict:
        return node
    out = {}
    for k, v in node.items():
        if k == "type" and type(v) is str and v in _GEMINI_TYPES:
            out[k] = _GEMINI_TYPES[v]
        else:
            out[k] = _normalize_schema(v)
    return out


def _translate_tools(raw_tools: list[dict]) -> list[dict]:
    out: list[dict] = []
    for entry in raw_tools:
        for decl in entry.get("functionDeclarations") or ():
            schema = decl.get("parametersJsonSchema")
            if schema is None and "parameters" in decl:
                schema = _normalize_schema(decl["parameters"])
            fn: dict = {"name": decl["name"]}
            if "description" in decl:
                fn["description"] = decl["description"]
            fn["parameters"] = schema if isinstance(schema, dict) else {"type": "object", "properties": {}}
            out.append({"type": "function", "function": fn})
    return out


def _model_turn_to_chat(parts: list[dict], pending_calls: list[tuple[str, str]], counter: list[int]) -> dict:
    texts: list[str] = []
    thoughts: list[str] = []
    calls: list[dict] = []
    for part in parts:
        if "text" in part:
            (thoughts if part.get("thought") else texts).append(part["text"])
        if "functionCall" in part:
            fc = part["functionCall"]
            cid = fc.get("id") or f"call_{counter[0]}"
            counter[0] += 1
            pending_calls.append((cid, fc["name"]))
            calls.append({
                "id": cid,
                "type": "function",
                "function": {"name": fc["name"], "arguments": json.dumps(fc.get("args", {}), ensure_ascii=False)},
            })
    msg: dict = {"role": "assistant", "content": "\n".join(texts)}
    if thoughts:
        msg["reasoning_content"] = "\n".join(thoughts)
    if calls:
        msg["tool_calls"] = calls
    return msg


def _match_call_id(fr: dict, pending_calls: list[tuple[str, str]], counter: list[int]) -> str:
    if fr.get("id"):
        for idx, (cid, _) in enumerate(pending_calls):
            if cid == fr["id"]:
                pending_calls.pop(idx)
                break
        return fr["id"]
    for idx, (cid, name) in enumerate(pending_calls):
        if name == fr["name"]:
            pending_calls.pop(idx)
            return cid
    cid = f"call_unmatched_{counter[0]}"
    counter[0] += 1
    return cid


def _responses_turn_to_chat(parts: list[dict], pending_calls: list[tuple[str, str]], counter: list[int]) -> list[dict]:
    msgs: list[dict] = []
    for part in parts:
        fr = part["functionResponse"]
        cid = _match_call_id(fr, pending_calls, counter)
        msgs.append({
            "role": "tool",
            "tool_call_id": cid,
            "content": json.dumps(fr.get("response", {}), ensure_ascii=False),
        })
    return msgs


def _translate_contents(body: dict) -> list[dict]:
    messages: list[dict] = []
    sys_inst = body.get("systemInstruction")
    if isinstance(sys_inst, dict):
        sys_text = "\n".join(p["text"] for p in sys_inst.get("parts") or () if "text" in p)
        if sys_text:
            messages.append({"role": "system", "content": sys_text})
    pending_calls: list[tuple[str, str]] = []
    counter = [0]
    for item in body["contents"]:
        parts = item["parts"]
        # agy 1.6.2 places functionResponse parts inside role="model" turns as well as role="user".
        if any("functionResponse" in p for p in parts):
            messages.extend(_responses_turn_to_chat(parts, pending_calls, counter))
        elif item["role"] == "model":
            messages.append(_model_turn_to_chat(parts, pending_calls, counter))
        else:
            text = "\n".join(p["text"] for p in parts if "text" in p)
            messages.append({"role": "user", "content": text})
    return messages


def gemini_request_to_chat(
    raw: bytes,
    limits: dict,
    model: str = "qwen4",
    reasoning: str | None = None,
) -> tuple[bytes, int, bool]:
    """Re-validate a guest Gemini body, DLP-scan it, and build a pinned Chat request."""
    request = strict_json_loads(raw)
    rebuilt, cap = rebuild_gemini(request, limits)
    rebuilt, findings, _ = scan_and_redact_body(rebuilt)
    if findings:
        raise ValueError("host content check failed")

    chat: dict = {
        "model": model,
        "messages": _translate_contents(rebuilt),
        "max_tokens": cap,
        "stream": True,
        "stream_options": {"include_usage": True},
        **MODELS[model].sampling,
    }
    if rebuilt.get("tools"):
        chat["tools"] = _translate_tools(rebuilt["tools"])
    fcc = (rebuilt.get("toolConfig") or {}).get("functionCallingConfig") or {}
    if fcc.get("mode") in _TOOL_CHOICE_MAP:
        chat["tool_choice"] = _TOOL_CHOICE_MAP[fcc["mode"]]
    if reasoning is not None:
        chat["reasoning_effort"] = reasoning

    chat, findings2, _ = scan_and_redact_body(chat)
    if findings2:
        raise ValueError("host content check failed")
    encoded = json.dumps(chat, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return encoded, len(encoded) + 16 * len(chat["messages"]) + cap, True


def _format_usage(usage: dict) -> dict:
    pt = int(usage["prompt_tokens"])
    ct = int(usage["completion_tokens"])
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    rt = int(reasoning) if type(reasoning) is int and 0 <= reasoning <= ct else 0
    meta: dict = {
        "promptTokenCount": pt,
        "candidatesTokenCount": ct - rt,
        "totalTokenCount": pt + ct,
    }
    if type(reasoning) is int and reasoning >= 0:
        meta["thoughtsTokenCount"] = rt
    if type(cached) is int and cached >= 0:
        meta["cachedContentTokenCount"] = cached
    return meta


def _safe_text(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def _sse_chunk(obj: dict) -> bytes:
    payload = json.dumps(obj, ensure_ascii=False, allow_nan=False)
    return b"data: " + payload.encode("utf-8", "replace") + b"\n\n"


class ChatToGeminiStream:
    """Incrementally translate OpenAI Chat SSE chunks into Gemini SSE chunks.

    Defers emitting the terminal finishReason + usageMetadata frame until the
    upstream Chat stream finishes cleanly, so a cut upstream stream never
    synthesizes a complete Gemini response (I9).
    """

    def __init__(self) -> None:
        self._buf = b""
        self._tools: dict[int, list[str]] = {}
        self._finish_reason: str = "STOP"
        self._usage: dict | None = None
        self._emitted_terminal = False

    def feed(self, chunk: bytes) -> list[bytes]:
        self._buf += chunk
        out: list[bytes] = []
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            line = line.strip()
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                continue
            try:
                ev = json.loads(payload)
            except ValueError:
                continue
            if type(ev) is dict:
                out.extend(self._handle_event(ev))
        return out

    def _collect_tool_deltas(self, tool_calls) -> None:
        for tc in tool_calls:
            if type(tc) is not dict:
                continue
            idx = int(tc.get("index", 0))
            slot = self._tools.setdefault(idx, ["", "", ""])
            if tc.get("id"):
                slot[0] = str(tc["id"])
            fn = tc.get("function") or {}
            if type(fn) is dict:
                if fn.get("name"):
                    slot[1] = str(fn["name"])
                if fn.get("arguments"):
                    slot[2] += str(fn["arguments"])

    def _handle_event(self, ev: dict) -> list[bytes]:
        out: list[bytes] = []
        if type(ev.get("usage")) is dict and "prompt_tokens" in ev["usage"]:
            self._usage = ev["usage"]
        for ch in ev.get("choices") or ():
            if type(ch) is not dict:
                continue
            reason = ch.get("finish_reason")
            if reason == "length":
                self._finish_reason = "MAX_TOKENS"
            elif type(reason) is str and reason:
                self._finish_reason = "STOP"
            delta = ch.get("delta")
            if type(delta) is not dict:
                continue
            parts: list[dict] = []
            if delta.get("reasoning_content"):
                parts.append({"thought": True, "text": str(delta["reasoning_content"])})
            if delta.get("content"):
                parts.append({"text": str(delta["content"])})
            if parts:
                out.append(_sse_chunk({"candidates": [{"content": {"role": "model", "parts": parts}}]}))
            if delta.get("tool_calls"):
                self._collect_tool_deltas(delta["tool_calls"])
        return out

    def _build_tool_parts(self) -> list[dict]:
        parts: list[dict] = []
        for idx, (cid, name, raw_args) in sorted(self._tools.items()):
            parsed = None
            if not raw_args.strip():
                parsed = {}
            else:
                try:
                    raw_bytes = raw_args.encode("utf-8")
                    decoded = strict_json_loads(raw_bytes)
                    if type(decoded) is dict:
                        # Ensure strict JSON serialization (reject lone surrogates / non-finite).
                        json.dumps(decoded, ensure_ascii=False, allow_nan=False).encode("utf-8")
                        parsed = decoded
                except (ValueError, Refused, UnicodeEncodeError):
                    parsed = None
            if parsed is None:
                # Pass malformed/truncated tool JSON back to the client instead of
                # aborting the relay as a platform error (F3), so the run counts.
                if name:
                    parts.append({"functionCall": {
                        "id": _safe_text(cid or f"call_{idx}"),
                        "name": _safe_text(name),
                        "args": {"_malformed_json_arguments": _safe_text(raw_args[:512])},
                    }})
                else:
                    parts.append({"text": "[malformed tool call]"})
                continue
            parts.append({"functionCall": {
                "id": _safe_text(cid or f"call_{idx}"),
                "name": _safe_text(name),
                "args": parsed,
            }})
        return parts

    def finish(self) -> list[bytes]:
        """Emit the terminal Gemini chunk once upstream usage is verified complete."""
        if self._emitted_terminal or self._usage is None:
            return []
        self._emitted_terminal = True
        parts = self._build_tool_parts()
        candidate: dict = {"finishReason": self._finish_reason}
        if parts:
            candidate["content"] = {"role": "model", "parts": parts}
        return [_sse_chunk({"candidates": [candidate], "usageMetadata": _format_usage(self._usage)})]
