"""What today's gateway refuses when a client uses its own vendor's model, piece by piece. Needs the recordings of
client_requests.py and codex_script_tool.py in OUT. At the end: random signatures against the secret scan."""

import base64
import json
import os
import sys

from common import AIBOX, OUT

sys.path.insert(0, str(AIBOX))
from gateway.server import (
    load_config,
    rebuild_anthropic,
    rebuild_responses,
    scan_and_redact_body,
    _responses_input_item,  # noqa: E402
    _responses_reasoning,
    _responses_text,
    _responses_tool,
)
from gateway.store import Refused  # noqa: E402

LIMITS = load_config()["limits"] | dict(responses_default_max_tokens=64000)


def ask(check, *args):
    try:
        check(*args)
        return "accepted"
    except Refused as err:
        return f"{err.code}: {err.message}"[:150]


body = json.loads((OUT / "requests-codex-script-full.json").read_text())[-1]
print("Codex 0.179.0 as gpt-6.3-astra")
seen = set()
for item in body["input"]:
    if (kind := (item["type"], item.get("role"))) not in seen:
        seen.add(kind)
        print("  item", *(k for k in kind if k), "->", ask(_responses_input_item, item, "x"))
for group in body["input"][0]["tools"]:
    for tool in group.get("tools", []):
        print(f"  tool {group['name']}.{tool['name']} ({tool['type']}) ->", ask(_responses_tool, tool, "x"))
print("  reasoning", body["reasoning"], "->", ask(_responses_reasoning, body["reasoning"], "x"))
print("  text", body["text"], "->", ask(_responses_text, body["text"], "x"))
rest = {k: v for k, v in body.items() if k not in ("input", "reasoning")} | dict(input=[i for i in body["input"] if i["type"] == "message"])
print("  everything else ->", ask(rebuild_responses, rest, LIMITS))

print("Claude Code 2.1.355 as claude-opus-5-6, prompt caching on")
body = json.loads((OUT / "requests-claude-claude-opus-5-6.json").read_text())[-1]["body"]
print("  as sent ->", ask(rebuild_anthropic, json.loads(json.dumps(body)), LIMITS))


def without(node, key):
    if isinstance(node, dict):
        return {k: without(v, key) for k, v in node.items() if k != key}
    return [without(v, key) for v in node] if isinstance(node, list) else node


print("  without cache_control ->", ask(rebuild_anthropic, without(body, "cache_control"), LIMITS))

count, found, changed = 20_000, 0, 0
for number in range(count):
    signature = (base64.b64encode if number % 2 else base64.urlsafe_b64encode)(os.urandom(1100)).decode()
    message = dict(messages=[dict(role="assistant", content=[dict(type="thinking", thinking="Next.", signature=signature)])])
    clean, findings, _ = scan_and_redact_body(message, active_key="sk-sbx-" + "simulated0" * 3)
    found += bool(findings)
    changed += clean["messages"][0]["content"][0]["signature"] != signature
print(f"secret scan: {count} random signatures, {found} false alarms, {changed} changed")
