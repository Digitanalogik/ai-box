"""Strict offline request contract for the first user turn. No provider connection."""
from controller.policy import POLICY, parse

LIMIT = 32768
MODEL = POLICY["model"]
FIELDS = {"model", "messages", "max_tokens", "tools"}


def catalog():
    # Rebuild approved definitions. No provider-side tools, shell or fetching URLs.
    return [{"type": "function", "function": {
        "name": "report_status",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"state": {"type": "string", "enum": ["done", "stuck"]}},
                       "required": ["state"]}}}]


def normalize(raw):
    if type(raw) is not bytes or len(raw) > LIMIT:
        raise ValueError("invalid body")
    try:
        body = parse(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("invalid JSON") from None
    if type(body) is not dict or set(body) - FIELDS or body.get("model") != MODEL["alias"]:
        raise ValueError("invalid envelope")
    cap = body.get("max_tokens", MODEL["max_tokens"])
    if type(cap) is not int or not 1 <= cap <= MODEL["max_tokens"]:
        raise ValueError("invalid output ceiling")
    messages = body.get("messages")
    if type(messages) is not list or len(messages) != 1:
        raise ValueError("one user message required")
    msg = messages[0]
    if (type(msg) is not dict or set(msg) != {"role", "content"} or msg["role"] != "user"
            or type(msg["content"]) is not str or not msg["content"].strip()
            or len(msg["content"].encode("utf-8")) > 16384):
        raise ValueError("invalid message")
    result = {"model": MODEL["alias"], "max_tokens": cap,
              "messages": [{"role": "user", "content": msg["content"]}]}
    if "tools" in body:
        import json
        if json.dumps(body["tools"], sort_keys=True) != json.dumps(catalog(), sort_keys=True):
            raise ValueError("tool catalog mismatch")
        result["tools"] = catalog()
    return result
