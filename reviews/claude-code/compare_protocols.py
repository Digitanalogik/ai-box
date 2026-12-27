"""Host: does the model service treat the same conversation alike on Chat and on Messages? (M3.8)

  python3 -B reviews/claude-code/compare_protocols.py > FILE        needs AIZEN_API_KEY and a free GPU

Sends one question per model and thinking level over both protocols, built by the relay's own functions, and one request
in the shape of Claude Code's normal mode, with a reminder between the turns. Prints token counts, finish reasons and
how much of the two answers is equal. It prints no prompt and no answer. Repeat it for a new version of the service.
"""
import http.client, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gateway.server import load_config  # noqa: E402
from tools import bench_series, m2_d1_spike as spike  # noqa: E402

LIMITS = load_config()["limits"]
SYSTEM = "Answer briefly."
QUESTION = "A farmer has 17 sheep. All but 9 run away, then 4 come back and 2 of those are sold. How many sheep are left?"
TOKENS = 400  # enough to compare the start of the reasoning, short enough for every level
BASH = {"name": "Bash", "description": "Run a command", "input_schema": {
    "type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}


def send(protocol, request, model, level, key):
    wire = spike.WIRES[protocol]
    body, _, _ = wire.body(json.dumps(dict(request, model=model, max_tokens=TOKENS)).encode(), LIMITS, model, level)
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=spike.RESPONSE_S)
    try:
        conn.request("POST", wire.path, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        resp = conn.getresponse()
        reply = json.loads(resp.read())
    finally:
        conn.close()
    if resp.status != 200:
        return dict(status=resp.status, error=str(reply.get("error", reply))[:200]), ""
    tokens, details = wire.usage(reply)
    if protocol == "chat":
        message = reply["choices"][0]["message"]
        text = (message.get("reasoning_content") or "") + (message.get("content") or "")
    else:
        text = "".join(b.get("thinking", "") + b.get("text", "") for b in reply["content"])
    return dict(status=200, tokens=tokens, cached=details.get("cached_tokens"), finish=details["finish_reasons"]), text


def main():
    key, out = os.environ["AIZEN_API_KEY"], {}
    chat = dict(messages=[dict(role="system", content=SYSTEM), dict(role="user", content=QUESTION)])
    messages = dict(system=SYSTEM, messages=[dict(role="user", content=QUESTION)])
    agent = dict(system=SYSTEM, tools=[BASH], messages=[
        dict(role="user", content="Run the tests."), dict(role="system", content="The date is 2026-12-22."),
        dict(role="assistant", content=[dict(type="thinking", thinking="Run them.", signature=""),
                                        dict(type="tool_use", id="toolu_1", name="Bash", input=dict(command="make test"))]),
        dict(role="user", content=[dict(type="tool_result", tool_use_id="toolu_1", content="1 failed", is_error=False)])])
    for model, (levels, _) in spike.MODELS.items():
        bench_series.cold_load(model, key)
        for level in levels:
            (a, text_a), (b, text_b) = send("chat", chat, model, level, key), send("messages", messages, model, level, key)
            equal = next((i for i, (x, y) in enumerate(zip(text_a, text_b)) if x != y), min(len(text_a), len(text_b)))
            out[f"{model}-{level}"] = dict(chat=a, messages=b, characters=[len(text_a), len(text_b)], equal_from_start=equal)
        out[f"{model} normal mode shape"] = send("messages", agent, model, levels[0], key)[0]
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
