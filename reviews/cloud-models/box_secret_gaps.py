"""The five examples of the audit of 2026-12-27 (M3.8), repeated against the gateway."""

import sys
from common import AIBOX

sys.path.insert(0, str(AIBOX))
from gateway.server import rebuild_anthropic, rebuild_openai, scan_and_redact_body
from gateway import gemini as g

L = {"max_tokens_cap": 262144, "default_max_tokens": 1024, "gemini_default_max_tokens": 64000}
K = "sk-sbx-liveRunVirtualKey1234567890abcdef"
A, B = "ghp_123456789012345678", "90123456789012345678"
cases = [
    (
        "F-GW-01a labels (messages)",
        rebuild_anthropic,
        {
            "model": "coder",
            "max_tokens": 64,
            "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {"name": K[:18], "id": K[18:]}}]}],
        },
    ),
    (
        "F-GW-01b labels (gemini)",
        g.rebuild_gemini,
        {"contents": [{"role": "model", "parts": [{"functionCall": {"name": "sh", "args": {"name": A, "status": B}}}]}]},
    ),
    (
        "F-GW-02 redacted_thinking",
        rebuild_anthropic,
        {
            "model": "coder",
            "max_tokens": 64,
            "messages": [
                {"role": "user", "content": A},
                {"role": "assistant", "content": [{"type": "redacted_thinking", "data": "opaque=="}]},
                {"role": "user", "content": B},
            ],
        },
    ),
    (
        "F-GW-03 tool descriptions (chat)",
        rebuild_openai,
        {
            "model": "coder",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "hi"}],
            "tools": [
                {"type": "function", "function": {"name": "f1", "description": A}},
                {"type": "function", "function": {"name": "f2", "description": B}},
            ],
        },
    ),
    (
        "F-GW-04 dict key/value",
        rebuild_anthropic,
        {
            "model": "coder",
            "max_tokens": 64,
            "messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "sh", "input": {A: B}}]}],
        },
    ),
]
for name, fn, req in cases:
    body, _ = fn(req, L)
    _, found, red = scan_and_redact_body(body, active_key=K)
    print(f"{name:36s} {'MISSED' if not found and not red else 'found'}")
body, _ = rebuild_openai({"model": "coder", "max_tokens": 64, "messages": [{"role": "user", "content": "key " + A + B}]}, L)
print("control: whole token in one text      ", "found" if scan_and_redact_body(body)[1] else "MISSED")
print(
    "control: an OpenRouter key in a prompt",
    "found" if scan_and_redact_body({"messages": [{"role": "user", "content": "sk-or-v1-" + "a1" * 32}]})[1] else "MISSED",
)
