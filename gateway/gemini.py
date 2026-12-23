"""Gemini Developer API protocol support for the hardened LLM gateway (ADR-0010).

Allowlist-rebuilds the recorded Antigravity CLI (`agy`) subset of
``/v1beta/models/<model>:streamGenerateContent?alt=sse``, enforces strict
input/output bounds (I5), extracts usage and tool-call intents for SSE
(I4, I9, AS-050), and refuses non-streaming ``:generateContent``,
provider-side tools, media blobs, file URIs, and unknown fields.

Standard library only. Every function stays at <= 20 decision points (M3.32).
"""
from __future__ import annotations

import json
import math
import re

from gateway.store import Refused

_MODEL_RX = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_ROUTE_RX = re.compile(
    r"^/v1beta/models/([A-Za-z0-9._-]{1,64}):(streamGenerateContent)(\?.*)?$"
)
_ROLES = frozenset({"user", "model"})
_SYSTEM_ROLES = frozenset({"user", "system"})
_TOOL_MODES = frozenset({"AUTO", "ANY", "NONE"})
_THINKING_LEVELS = frozenset({
    "MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH",
    "minimal", "low", "medium", "high", "xhigh",
})
_TOP_KEYS = frozenset({
    "contents", "systemInstruction", "tools", "toolConfig", "generationConfig",
})
_GEN_KEYS = frozenset({
    "maxOutputTokens", "temperature", "topP", "candidateCount", "thinkingConfig",
})
_THINKING_KEYS = frozenset({"includeThoughts", "thinkingBudget", "thinkingLevel"})
_PART_KEYS = frozenset({"text", "thought", "thoughtSignature", "functionCall", "functionResponse"})
_DECL_KEYS = frozenset({"name", "description", "parameters", "parametersJsonSchema"})
_FORBIDDEN_TOOLS = frozenset({"googleSearch", "codeExecution", "urlContext", "googleMaps", "googleSearchRetrieval"})

# Antigravity CLI 1.6.2 hardcodes maxOutputTokens=65536 with no documented CLI
# or settings key to lower it (Step 1 recording). Pin to max_tokens_cap (32000,
# ADR-0005) while still rejecting every other out-of-range value fail-closed (I5).
AGY_FIXED_MAX_OUTPUT_TOKENS = 65536
MAX_TOOLS = 32
MAX_DECLS_PER_TOOL = 64
MAX_NAME_LEN = 128
MAX_SIG_LEN = 16384


def _is_nonneg_int(val) -> bool:
    return type(val) is int and val >= 0


def _check_unknown(obj, allowed: frozenset[str], where: str) -> None:
    if type(obj) is not dict:
        raise Refused(400, "invalid_value", f"{where}: must be an object")
    extra = sorted(set(obj) - allowed)
    if extra:
        raise Refused(400, "unknown_field", f"{where}: field(s) not accepted: {', '.join(extra)}")


def parse_route(path: str) -> tuple[str | None, str | None, bool | None]:
    """Match strictly the streaming Gemini generate endpoint; refuse query keys (I1)."""
    match = _ROUTE_RX.fullmatch(path)
    if not match:
        return None, None, None
    model, _action, query = match.groups()
    if query != "?alt=sse":
        return None, None, None
    return "gemini", model, True


def upstream_path(base_path: str, real_model: str, stream: bool) -> str:
    if not _MODEL_RX.fullmatch(real_model):
        raise Refused(400, "invalid_model", "invalid upstream Gemini model name")
    if not stream:
        raise Refused(400, "invalid_value", "only streaming Gemini generateContent is supported")
    root = base_path.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return f"{root}/v1beta/models/{real_model}:streamGenerateContent?alt=sse"


def _rebuild_function_call(fc, where: str) -> dict:
    _check_unknown(fc, frozenset({"id", "name", "args"}), where)
    name = fc.get("name")
    if type(name) is not str or not name or len(name) > MAX_NAME_LEN:
        raise Refused(400, "invalid_value", f"{where}.name must be a non-empty string")
    args = fc.get("args", {})
    if type(args) is not dict:
        raise Refused(400, "invalid_value", f"{where}.args must be an object")
    out = {"name": name, "args": args}
    if "id" in fc:
        if type(fc["id"]) is not str or len(fc["id"]) > MAX_NAME_LEN:
            raise Refused(400, "invalid_value", f"{where}.id must be a short string")
        out["id"] = fc["id"]
    return out


def _rebuild_function_response(fr, where: str) -> dict:
    _check_unknown(fr, frozenset({"id", "name", "response"}), where)
    name = fr.get("name")
    if type(name) is not str or not name or len(name) > MAX_NAME_LEN:
        raise Refused(400, "invalid_value", f"{where}.name must be a non-empty string")
    resp = fr.get("response")
    if type(resp) is not dict:
        raise Refused(400, "invalid_value", f"{where}.response must be an object")
    out = {"name": name, "response": resp}
    if "id" in fr:
        if type(fr["id"]) is not str or len(fr["id"]) > MAX_NAME_LEN:
            raise Refused(400, "invalid_value", f"{where}.id must be a short string")
        out["id"] = fr["id"]
    return out


def _rebuild_part(part, where: str) -> dict:
    if type(part) is not dict:
        raise Refused(400, "content_type_not_allowed", f"{where}: part must be an object")
    if "inlineData" in part or "fileData" in part:
        raise Refused(400, "content_type_not_allowed",
                      f"{where}: media blobs and file URIs are refused")
    _check_unknown(part, _PART_KEYS, where)
    kinds = [k for k in ("text", "functionCall", "functionResponse") if k in part]
    if len(kinds) != 1:
        raise Refused(400, "invalid_content",
                      f"{where}: part must carry exactly one of text, functionCall, or functionResponse")
    kind = kinds[0]
    out = _rebuild_part_payload(kind, part[kind], where)
    if "thought" in part:
        if kind != "text" or type(part["thought"]) is not bool:
            raise Refused(400, "invalid_value", f"{where}.thought requires a text part and boolean value")
        out["thought"] = part["thought"]
    if "thoughtSignature" in part:
        sig = part["thoughtSignature"]
        if kind == "functionResponse" or type(sig) is not str or len(sig) > MAX_SIG_LEN:
            raise Refused(400, "invalid_value", f"{where}.thoughtSignature must be a bounded string on text/functionCall")
        out["thoughtSignature"] = sig
    return out


def _rebuild_part_payload(kind: str, val, where: str) -> dict:
    if kind == "text":
        if type(val) is not str:
            raise Refused(400, "invalid_content", f"{where}.text must be a string")
        return {"text": val}
    if kind == "functionCall":
        return {"functionCall": _rebuild_function_call(val, f"{where}.functionCall")}
    return {"functionResponse": _rebuild_function_response(val, f"{where}.functionResponse")}


def _rebuild_content(item, where: str) -> dict:
    _check_unknown(item, frozenset({"role", "parts"}), where)
    role = item.get("role")
    if type(role) is not str or role not in _ROLES:
        raise Refused(400, "invalid_role", f"{where}: role {role!r} not accepted")
    raw_parts = item.get("parts")
    if type(raw_parts) is not list or not raw_parts:
        raise Refused(400, "invalid_content", f"{where}.parts must be a non-empty list")
    parts = [_rebuild_part(p, f"{where}.parts[{j}]") for j, p in enumerate(raw_parts)]
    has_resp = any("functionResponse" in p for p in parts)
    if has_resp and not all("functionResponse" in p for p in parts):
        raise Refused(400, "invalid_content", f"{where}: functionResponse turns cannot mix other part kinds")
    if role == "user" and any("functionCall" in p or p.get("thought") is True for p in parts):
        raise Refused(400, "invalid_content", f"{where}: user turns cannot carry functionCall or thought parts")
    return {"role": role, "parts": parts}


def _rebuild_system(sys_inst) -> dict:
    _check_unknown(sys_inst, frozenset({"role", "parts"}), "systemInstruction")
    out = {}
    if "role" in sys_inst:
        if type(sys_inst["role"]) is not str or sys_inst["role"] not in _SYSTEM_ROLES:
            raise Refused(400, "invalid_role", "systemInstruction.role not accepted")
        out["role"] = sys_inst["role"]
    raw_parts = sys_inst.get("parts")
    if type(raw_parts) is not list or not raw_parts:
        raise Refused(400, "invalid_content", "systemInstruction.parts must be a non-empty list")
    parts = []
    for i, part in enumerate(raw_parts):
        w = f"systemInstruction.parts[{i}]"
        _check_unknown(part, frozenset({"text"}), w)
        if type(part.get("text")) is not str:
            raise Refused(400, "content_type_not_allowed", f"{w}: only text parts are accepted")
        parts.append({"text": part["text"]})
    out["parts"] = parts
    return out


def _rebuild_declaration(decl, where: str) -> dict:
    _check_unknown(decl, _DECL_KEYS, where)
    name = decl.get("name")
    if type(name) is not str or not name or len(name) > MAX_NAME_LEN:
        raise Refused(400, "invalid_value", f"{where}.name must be a non-empty string")
    out = {"name": name}
    if "description" in decl:
        if type(decl["description"]) is not str:
            raise Refused(400, "invalid_value", f"{where}.description must be a string")
        out["description"] = decl["description"]
    if "parameters" in decl and "parametersJsonSchema" in decl:
        raise Refused(400, "invalid_value",
                      f"{where}: specify at most one of parameters or parametersJsonSchema")
    for schema_key in ("parameters", "parametersJsonSchema"):
        if schema_key in decl:
            if type(decl[schema_key]) is not dict:
                raise Refused(400, "invalid_value", f"{where}.{schema_key} must be an object")
            out[schema_key] = decl[schema_key]
    return out


def _rebuild_tools(raw_tools) -> list[dict]:
    if type(raw_tools) is not list or len(raw_tools) > MAX_TOOLS:
        raise Refused(400, "invalid_value", f"tools must be a list of at most {MAX_TOOLS} entries")
    rebuilt = []
    for i, entry in enumerate(raw_tools):
        w = f"tools[{i}]"
        if type(entry) is not dict:
            raise Refused(400, "invalid_value", f"{w}: must be an object")
        forbidden = sorted(set(entry) & _FORBIDDEN_TOOLS)
        if forbidden:
            raise Refused(400, "tool_type_not_allowed",
                          f"{w}: provider-side tool(s) refused: {', '.join(forbidden)}")
        _check_unknown(entry, frozenset({"functionDeclarations"}), w)
        decls = entry.get("functionDeclarations")
        if type(decls) is not list or not decls or len(decls) > MAX_DECLS_PER_TOOL:
            raise Refused(400, "invalid_value", f"{w}.functionDeclarations must be a bounded non-empty list")
        rebuilt.append({
            "functionDeclarations": [
                _rebuild_declaration(d, f"{w}.functionDeclarations[{j}]") for j, d in enumerate(decls)
            ],
        })
    return rebuilt


def _rebuild_tool_config(cfg) -> dict:
    _check_unknown(cfg, frozenset({"functionCallingConfig"}), "toolConfig")
    fcc = cfg.get("functionCallingConfig")
    if fcc is None:
        return {}
    _check_unknown(fcc, frozenset({"mode"}), "toolConfig.functionCallingConfig")
    out = {}
    if "mode" in fcc:
        if type(fcc["mode"]) is not str or fcc["mode"] not in _TOOL_MODES:
            raise Refused(400, "invalid_value", "unsupported functionCallingConfig.mode")
        out["mode"] = fcc["mode"]
    return {"functionCallingConfig": out}


def _rebuild_thinking_config(tc, cap: int) -> dict:
    _check_unknown(tc, _THINKING_KEYS, "generationConfig.thinkingConfig")
    out = {}
    if "includeThoughts" in tc:
        if type(tc["includeThoughts"]) is not bool:
            raise Refused(400, "invalid_value", "thinkingConfig.includeThoughts must be a boolean")
        out["includeThoughts"] = tc["includeThoughts"]
    if "thinkingBudget" in tc:
        tb = tc["thinkingBudget"]
        if type(tb) is not int or not (-1 <= tb <= cap):
            raise Refused(400, "invalid_value",
                          f"thinkingConfig.thinkingBudget must be -1 or an integer in 0..{cap}")
        out["thinkingBudget"] = tb
    if "thinkingLevel" in tc:
        lvl = tc["thinkingLevel"]
        if type(lvl) is not str or lvl not in _THINKING_LEVELS:
            raise Refused(400, "invalid_value", "unsupported thinkingConfig.thinkingLevel")
        out["thinkingLevel"] = lvl
    return out


def _validate_max_output(want, limits: dict) -> int:
    cap = limits["max_tokens_cap"]
    if want is None:
        return min(int(limits.get("gemini_default_max_tokens", cap)), cap)
    if type(want) is not int:
        raise Refused(400, "invalid_max_tokens", f"maxOutputTokens must be an integer between 1 and {cap}")
    if want == AGY_FIXED_MAX_OUTPUT_TOKENS:
        return cap
    if not 1 <= want <= cap:
        raise Refused(400, "invalid_max_tokens", f"maxOutputTokens must be an integer between 1 and {cap}")
    return want


def _check_finite_range(val, low: float, high: float, *, low_open: bool, msg: str):
    if type(val) not in (int, float) or type(val) is bool or not math.isfinite(val):
        raise Refused(400, "invalid_value", msg)
    if (val <= low if low_open else val < low) or val > high:
        raise Refused(400, "invalid_value", msg)
    return val


def _validate_gen_scalars(gen: dict, out: dict) -> None:
    if "temperature" in gen:
        out["temperature"] = _check_finite_range(
            gen["temperature"], 0.0, 2.0, low_open=False,
            msg="generationConfig.temperature must be between 0 and 2",
        )
    if "topP" in gen:
        out["topP"] = _check_finite_range(
            gen["topP"], 0.0, 1.0, low_open=True,
            msg="generationConfig.topP must be in (0, 1]",
        )
    if "candidateCount" in gen:
        if type(gen["candidateCount"]) is not int or gen["candidateCount"] != 1:
            raise Refused(400, "invalid_value", "generationConfig.candidateCount must be 1")
        out["candidateCount"] = 1


def _rebuild_generation_config(gen, limits: dict) -> tuple[dict, int]:
    _check_unknown(gen, _GEN_KEYS, "generationConfig")
    if "maxOutputTokens" in gen and gen["maxOutputTokens"] is None:
        raise Refused(400, "invalid_max_tokens", "maxOutputTokens must not be null")
    max_out = _validate_max_output(gen.get("maxOutputTokens"), limits)
    out: dict = {"maxOutputTokens": max_out}
    _validate_gen_scalars(gen, out)
    if "thinkingConfig" in gen:
        out["thinkingConfig"] = _rebuild_thinking_config(gen["thinkingConfig"], limits["max_tokens_cap"])
    return out, max_out


def rebuild_gemini(req: dict, limits: dict) -> tuple[dict, int]:
    """Allowlist-rebuild a Gemini generateContent / streamGenerateContent body."""
    _check_unknown(req, _TOP_KEYS, "request")
    raw_contents = req.get("contents")
    if type(raw_contents) is not list or not raw_contents:
        raise Refused(400, "invalid_messages", "contents must be a non-empty list")
    out: dict = {
        "contents": [_rebuild_content(item, f"contents[{i}]") for i, item in enumerate(raw_contents)],
    }
    if "systemInstruction" in req:
        out["systemInstruction"] = _rebuild_system(req["systemInstruction"])
    if "tools" in req:
        rebuilt_tools = _rebuild_tools(req["tools"])
        if rebuilt_tools:
            out["tools"] = rebuilt_tools
    if "toolConfig" in req:
        rebuilt_tc = _rebuild_tool_config(req["toolConfig"])
        if rebuilt_tc:
            out["toolConfig"] = rebuilt_tc
    if "generationConfig" in req:
        gen_out, max_out = _rebuild_generation_config(req["generationConfig"], limits)
    else:
        max_out = _validate_max_output(None, limits)
        gen_out = {"maxOutputTokens": max_out}
    out["generationConfig"] = gen_out
    return out, max_out


def gemini_usage_from_meta(meta) -> tuple[bool, int, int, dict]:
    """Parse Gemini usageMetadata into (complete, in_tokens, out_tokens, details).

    Requires explicit output counter presence and consistent total/cached counts
    before a call may settle (I9).
    """
    if type(meta) is not dict:
        return False, 0, 0, {}
    u_in = meta.get("promptTokenCount")
    if not _is_nonneg_int(u_in) or ("candidatesTokenCount" not in meta and "thoughtsTokenCount" not in meta):
        return False, 0, 0, {}
    cand = meta.get("candidatesTokenCount", 0)
    thoughts = meta.get("thoughtsTokenCount", 0)
    if not (_is_nonneg_int(cand) and _is_nonneg_int(thoughts)):
        return False, 0, 0, {}
    u_out = cand + thoughts
    if u_in + u_out <= 0:
        return False, 0, 0, {}
    if "totalTokenCount" in meta:
        total = meta["totalTokenCount"]
        if not _is_nonneg_int(total) or total != u_in + u_out:
            return False, 0, 0, {}
    details: dict = {}
    if "cachedContentTokenCount" in meta:
        cached = meta["cachedContentTokenCount"]
        if not _is_nonneg_int(cached) or cached > u_in:
            return False, 0, 0, {}
        details["cached_tokens"] = cached
    if "thoughtsTokenCount" in meta:
        details["reasoning_tokens"] = thoughts
    return True, u_in, u_out, details


def extract_gemini_usage(body: dict, status: int) -> tuple[bool, int, int]:
    if status != 200 or type(body) is not dict:
        return False, 0, 0
    ok, u_in, u_out, _ = gemini_usage_from_meta(body.get("usageMetadata"))
    return ok, u_in, u_out


def gemini_calls_from_body(body: dict) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    if type(body) is not dict:
        return calls
    for cand in body.get("candidates") or []:
        if type(cand) is not dict:
            continue
        content = cand.get("content")
        parts = content.get("parts") if type(content) is dict else None
        for part in parts or []:
            if type(part) is dict and type(part.get("functionCall")) is dict:
                fc = part["functionCall"]
                name = str(fc.get("name") or "")
                args = json.dumps(fc.get("args", {}), ensure_ascii=False)
                calls.append((name, args))
    return calls


def gemini_finish_reasons(candidates, *, tool_call_seen: bool = False) -> list[str]:
    out: list[str] = []
    if type(candidates) is not list:
        return out
    for cand in candidates:
        if type(cand) is not dict:
            continue
        reason = cand.get("finishReason")
        if type(reason) is not str or not reason:
            continue
        if reason == "MAX_TOKENS":
            out.append("length")
        elif reason == "STOP":
            out.append("tool_calls" if tool_call_seen else "stop")
        else:
            out.append(reason.lower()[:32])
    return out[:8]


def gemini_reply_details(body: dict) -> dict:
    if type(body) is not dict:
        return {}
    _, _, _, details = gemini_usage_from_meta(body.get("usageMetadata"))
    calls = gemini_calls_from_body(body)
    reasons = gemini_finish_reasons(body.get("candidates"), tool_call_seen=bool(calls))
    if reasons:
        details["finish_reasons"] = reasons
    return details


def sniff_gemini_event(sniffer, ev: dict) -> None:
    """Update a StreamSniffer instance from one decoded Gemini SSE JSON object."""
    cands = ev.get("candidates")
    if type(cands) is list:
        for cand in cands:
            if type(cand) is not dict:
                continue
            content = cand.get("content")
            parts = content.get("parts") if type(content) is dict else None
            for part in parts or []:
                if type(part) is not dict:
                    continue
                if part.get("text"):
                    sniffer.saw_first_token = True
                if type(part.get("functionCall")) is dict:
                    fc = part["functionCall"]
                    sniffer.saw_first_token = True
                    sniffer.saw_tool_call = True
                    idx = len(sniffer.tools)
                    sniffer.tools[idx] = [
                        str(fc.get("name") or ""),
                        json.dumps(fc.get("args", {}), ensure_ascii=False),
                    ]
        reasons = gemini_finish_reasons(cands, tool_call_seen=sniffer.saw_tool_call)
        if reasons:
            sniffer.finish = reasons
            sniffer.saw_done = True
    if "usageMetadata" in ev:
        ok, u_in, u_out, details = gemini_usage_from_meta(ev.get("usageMetadata"))
        if ok:
            sniffer.usage = {"in": u_in, "out": u_out}
            sniffer.has_in = True
            sniffer.has_out = True
            sniffer.details.update(details)
