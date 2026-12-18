"""M3.5 Radiance reasoning calibration: qwen4 thinking-mode evidence on Chat Completions.

Host-only, standard-library CLI. The default offline dry run prints the planned cases
without reading credentials; ``--live`` runs a fixed series of 14 sequential requests
(7 control cases x JSON/SSE) against the resident local Radiance 2.5.0 ``qwen4`` on
127.0.0.1:8000 and records per-case evidence: server/model identity, reported
defaults, requested settings, independently observable effective mode, HTTP status,
finish reason, elapsed time, token counts and engine counter deltas. Responses and
Messages stay out of this slice. No gateway, adapter, model setting, server
configuration or sandbox allowlist is changed; no redirect is followed, nothing is
retried. Provider calibration only: token counts alone cannot establish the mode,
and unknown modes stay out of controlled comparisons.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gateway.server import (Refused, StreamSniffer, _extract_complete_usage, _is_nonneg_int,
                            provider_details, sha16, strict_json_loads)
from tools import m2_d1_spike as spike

HOST, PORT = "127.0.0.1", 8000
MODEL = "qwen4"
ENDPOINT_PATH = "/v1/chat/completions"
TIMEOUT = 600.0        # bounded per-request timeout, seconds
JSON_LIMIT = 1 << 20   # bounded JSON response size
SSE_LIMIT = 8 << 20    # bounded SSE response size
SSE_LINE_LIMIT = 1 << 16
MAX_TOKENS = 2048
PROMPT = "What is 17 + 25? Reply with only the number."
COMMON = {"temperature": 0.0, "top_p": 1.0, "max_tokens": MAX_TOKENS}
# First omit both controls; then vary only reasoning_effort; finally omit effort and
# send chat_template_kwargs.enable_thinking as direct host controls only.
CASES = (
    ("baseline", {}),
    ("effort-minimal", {"reasoning_effort": "minimal"}),
    ("effort-low", {"reasoning_effort": "low"}),
    ("effort-medium", {"reasoning_effort": "medium"}),
    ("effort-high", {"reasoning_effort": "high"}),
    ("thinking-off", {"chat_template_kwargs": {"enable_thinking": False}}),
    ("thinking-on", {"chat_template_kwargs": {"enable_thinking": True}}),
)
TRANSPORTS = ("json", "sse")
IDENTITY_KEYS = ("model_file", "build", "max_model_len", "n_ctx", "total_slots",
                 "state_before", "state_after")


def plan() -> list[dict]:
    """The fixed 14-request series: case-major, JSON then SSE."""
    out = []
    for case, settings in CASES:
        for transport in TRANSPORTS:
            body = {"model": MODEL, "messages": [{"role": "user", "content": PROMPT}],
                    **COMMON, **settings}
            if transport == "sse":
                body["stream"] = True
                body["stream_options"] = {"include_usage": True}
            out.append({"id": f"{case}/{transport}", "case": case, "transport": transport,
                        "settings": settings, "body": body})
    return out


def dry_plan() -> dict:
    """Offline plan: case IDs and parameters only; no credentials, no network, no files."""
    return {"mode": "dry-run", "endpoint": f"http://{HOST}:{PORT}{ENDPOINT_PATH}",
            "model": MODEL, "prompt_sha256": sha16(PROMPT), "common": COMMON,
            "requests": [{"id": e["id"], "case": e["case"], "transport": e["transport"],
                          "settings": e["settings"]} for e in plan()],
            "note": "provider calibration only; --live needs a reserved GPU and AIZEN_API_KEY"}


def _ms(started: float) -> float:
    return round(max(0.0, time.monotonic() - started) * 1000.0, 1)


def _exchange(entry: dict, key: str):
    """One bounded POST with no redirect and no retry. Returns (status, payload, elapsed_ms)."""
    body = json.dumps(entry["body"], ensure_ascii=False, allow_nan=False).encode()
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
               "Accept": "text/event-stream" if entry["transport"] == "sse" else "application/json",
               "Content-Length": str(len(body))}
    started = time.monotonic()
    conn = HTTPConnection(HOST, PORT, timeout=TIMEOUT)
    try:
        conn.request("POST", ENDPOINT_PATH, body=body, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        if entry["transport"] == "sse":
            sniff, raw, total = StreamSniffer("openai"), bytearray(), 0
            while not sniff.saw_done:
                line = resp.readline(SSE_LINE_LIMIT)
                if not line:
                    break
                total += len(line)
                if total > SSE_LIMIT:
                    raise ValueError("SSE response exceeds the size bound")
                raw += line
                sniff.feed(line)
            return status, {"sniff": sniff, "raw": bytes(raw)}, _ms(started)
        return status, {"data": resp.read(JSON_LIMIT)}, _ms(started)
    finally:
        conn.close()


def _error_code(raw: bytes):
    """Only the short machine code of a refusal, never its message or body."""
    try:
        err = json.loads(raw.decode("utf-8", "replace")).get("error")
    except (ValueError, AttributeError):
        return None
    code = err.get("code") if type(err) is dict else None
    return code if type(code) is str and 0 < len(code) <= 64 and code.isprintable() else None


def _finish_reason(body: dict):
    choices = body.get("choices")
    if type(choices) is list and choices and type(choices[0]) is dict:
        reason = choices[0].get("finish_reason")
        if type(reason) is str:
            return reason[:32]
    return None


def _assess(entry: dict, key: str, status: int, payload: dict, elapsed: float,
            fleet_before: dict):
    """Build one case record. Returns (record, halt_reason_or_None)."""
    base = {"id": entry["id"], "case": entry["case"], "transport": entry["transport"],
            "status": status, "elapsed_ms": elapsed}
    if status >= 400:
        raw = payload["data"] if "data" in payload else payload["raw"]
        return dict(base, outcome="refused", error_code=_error_code(raw)), None
    if status != 200:
        return dict(base, outcome="invalid"), "unexpected HTTP status; redirects are never followed"
    prov = spike._provider(key, fleet_before)
    delta = prov.get("delta")
    if not delta:
        return dict(base, outcome="invalid"), "engine counters unreadable for this case"
    if "data" in payload:
        try:
            body = strict_json_loads(payload["data"])
        except (Refused, ValueError, RecursionError):
            return dict(base, outcome="invalid"), "JSON response is not strict JSON"
        complete, u_in, u_out = _extract_complete_usage("openai", body, status)
        details, finish = provider_details(body), _finish_reason(body)
    else:
        sniff = payload["sniff"]
        complete = sniff.complete
        u_in, u_out = sniff.usage["in"], sniff.usage["out"]
        details = sniff.details
        finish = sniff.finish[0][:32] if sniff.finish else None
    if not complete:
        return dict(base, outcome="invalid"), "usage missing or stream incomplete"
    cached, reasoning = details.get("cached_tokens"), details.get("reasoning_tokens")
    mode = "thinking" if _is_nonneg_int(reasoning) and reasoning > 0 else "unknown"
    check = spike._usage_check([{"tokens": [u_in, u_out], "cached": cached,
                                 "finish": [finish] if finish else None}], delta)
    record = dict(base, outcome="accepted" if check["settled"] else "invalid",
                  finish_reason=finish,
                  tokens={"input": u_in, "cached": cached, "generated": u_out,
                          "reasoning": reasoning},
                  effective_mode=mode, counter_delta=delta, usage_check=check)
    if not check["settled"]:
        return record, "engine counters do not match the case usage (unexplained usage)"
    return record, None


def run_live(key: str) -> None:
    """Sequential live series. Prints the evidence JSON; halts nonzero on invalid evidence."""
    fleet0 = spike._fleet(key)
    if fleet0.get("state") != "resident":
        raise RuntimeError("qwen4 is not resident on the fixed loopback port; refusing to run")
    prov0 = spike._provider(key, fleet0)
    if prov0.get("error") or prov0.get("model_file") is None:
        raise RuntimeError("provider identity unreadable; refusing to run")
    cases, halt, at = [], None, None
    for entry in plan():
        at = entry["id"]
        fleet_before = spike._fleet(key)
        if fleet_before.get("state") != "resident":
            halt = "model state is not resident before " + at
            break
        try:
            status, payload, elapsed = _exchange(entry, key)
        except (OSError, HTTPException) as exc:
            halt = f"transport error on {at}: {type(exc).__name__}"
            break
        except ValueError as exc:
            halt = f"response bound violated on {at}: {exc}"
            break
        record, reason = _assess(entry, key, status, payload, elapsed, fleet_before)
        cases.append(record)
        if reason:
            halt = reason
            break
    prov_end = spike._provider(key, fleet0)
    if halt is None:
        if prov_end.get("error") or prov_end.get("model_file") is None:
            halt = "provider identity unreadable at the end of the series"
        elif ((prov_end.get("model_file"), prov_end.get("build"))
              != (prov0.get("model_file"), prov0.get("build"))):
            halt = "model identity changed during the series"
        elif prov_end.get("state_after") != "resident":
            halt = "model is not resident at the end of the series"
    accepted = [c for c in cases if c["outcome"] == "accepted"]
    refused = [c for c in cases if c["outcome"] == "refused"]
    modes = {c["id"]: c["effective_mode"] for c in accepted}
    evidence = {
        "mode": "live", "endpoint": f"http://{HOST}:{PORT}{ENDPOINT_PATH}", "model": MODEL,
        "prompt_sha256": sha16(PROMPT),
        "provider": {"start": {k: prov0.get(k) for k in IDENTITY_KEYS},
                     "end": {k: prov_end.get(k) for k in IDENTITY_KEYS},
                     "defaults": prov0.get("defaults"), "delta_total": prov_end.get("delta")},
        "cases": cases,
        "summary": {"accepted": len(accepted),
                    "refused": [{"id": c["id"], "status": c["status"],
                                 "error_code": c["error_code"]} for c in refused],
                    "modes": modes,
                    "single_common_mode": (len(set(modes.values())) == 1
                                           and "unknown" not in modes.values()),
                    "truncated": [c["id"] for c in accepted if c["finish_reason"] == "length"],
                    "halt": {"reason": halt, "at": at} if halt else None},
        "claims": {"provider_calibration_only": True},
    }
    print(json.dumps(evidence, indent=2, sort_keys=True))
    if halt:
        raise SystemExit("invalid evidence: " + halt)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="run the 14-request series against the resident local qwen4 "
                             "(requires AIZEN_API_KEY; only with a reserved GPU)")
    args = parser.parse_args(argv)
    if not args.live:
        print(json.dumps(dry_plan(), indent=2, sort_keys=True))
        return
    key = os.environ.get("AIZEN_API_KEY")
    if not key:
        raise ValueError("missing host key")
    run_live(key)


if __name__ == "__main__":
    main()