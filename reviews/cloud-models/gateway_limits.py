"""What today's gateway does to a request that is not meant for Radiance: fixed sampling for every model, and a limit on Gemini's signatures."""

import json
import sys

from common import AIBOX

sys.path.insert(0, str(AIBOX))
from gateway import gemini, server  # noqa: E402
from gateway.models import MODELS  # noqa: E402
from gateway.server import load_config  # noqa: E402
from gateway.store import Refused  # noqa: E402
from tools import gemini_bridge, m2_d1_spike as relay  # noqa: E402

for name in ("claude-opus-5-6", "gpt-6.3-astra", "gemini-4-neon", "qwen/qwen4-35b-a3b"):
    print(f"sampling that the gateway adds for {name}: {server.benchmark_sampling(name)}")
MODELS["claude-opus-5-6"] = MODELS["qwen4"]._replace(sampling={})
try:
    print("with a row of its own and no values:", server.benchmark_sampling("claude-opus-5-6"))
except KeyError as err:
    print("with a row of its own and no values: KeyError", err)

LIMITS = load_config()["limits"] | relay.RELAY_LIMITS | dict(max_tokens_cap=64000, gemini_default_max_tokens=64000)


def request(signature):
    call = dict(functionCall=dict(name="sh", args=dict(command="ls")), thoughtSignature=signature)
    return dict(
        contents=[
            dict(role="user", parts=[dict(text="hi")]),
            dict(role="model", parts=[call]),
            dict(role="user", parts=[dict(functionResponse=dict(name="sh", response=dict(output="ok")))]),
        ]
    )


body, _ = gemini.rebuild_gemini(request("MARKER"), LIMITS)
chat, _, _ = gemini_bridge.gemini_request_to_chat(json.dumps(request("MARKER")).encode(), LIMITS)
print("Gemini signature kept by the gateway:", "MARKER" in json.dumps(body), "| kept by the translation for Radiance:", "MARKER" in chat.decode())
for size in (16_384, 16_385):
    try:
        gemini.rebuild_gemini(request("A" * size), LIMITS)
        print(f"Gemini signature of {size} characters: accepted")
    except Refused as err:
        print(f"Gemini signature of {size} characters: refused ({err.code})")
