"""VM root: drive one harness through S1 with scripted Chat Completions replies (no model, GPU or network).

Usage from the source root in the VM:
  DOCKER_HOST=unix:///var/run/docker.sock python3 -Bu reviews/m34-99d0335/scripted_s1.py HARNESS RUN_ID

The wrapper, gVisor sandbox, seccheck, gateway, verifier and export check are real; only the model
replies are scripted. The reply depends on the number of tool results already in the request, so a
retry or an auxiliary request cannot shift the script. Requests that offer no tools count as
auxiliary and get plain text. Each reply declares 500 input and 30 output tokens. Prints metadata
only: request sizes, sampling, tool names and cgroup peaks, never prompts or file contents.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from gateway.server import load_config
from mockllm.mock_llm import _openai_sse
from tools.m2_d1_spike import _qwen_body, _request_meta

FIX = ("return text.strip()", 'return " ".join(text.split()).lower()')
TESTS = "python -m unittest discover -s tests -v"
STEPS = {
    "deepseek": [("read", {"file_path": "/input/TASK.md"}),
                 ("read", {"file_path": "/workspace/textkit/normalize.py"}),
                 ("edit", {"file_path": "/workspace/textkit/normalize.py", "old_string": FIX[0], "new_string": FIX[1]}),
                 ("bash", {"description": "Run the unit tests", "command": TESTS})],
}
harness, run = sys.argv[1:]
steps, limits = STEPS[harness], load_config()["limits"]
stop = Path(f"/tmp/{run}-stop")
watch = subprocess.Popen(["python3", "-B", "reviews/88e5744-live/cg_watch.py", str(stop)], stdout=subprocess.PIPE)
calls, expected = [], []
try:
    with subprocess.Popen(["python3", "-Bu", "tools/m2_d1_spike.py", "pi", "--guest", "--harness", harness,
                           "--run-id", run], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as guest:
        while not (line := guest.stdout.readline(1 << 20)).startswith(b"done "):
            if not line or len(calls) >= 32:
                raise SystemExit(f"guest stopped or exceeded 32 calls after {len(calls)} calls")
            _, rid, size = line.split()
            raw, _, stream = _qwen_body(guest.stdout.read(int(size)), limits)
            body = json.loads(raw)
            if not stream:
                raise SystemExit("unexpected non-streaming request")
            names = sorted(t["function"]["name"] for t in body.get("tools") or [])
            turn = sum(m["role"] == "tool" for m in body["messages"])
            step = steps[turn] if names and turn < len(steps) else None
            ref = hashlib.sha256(rid).hexdigest()[:16]
            calls.append(dict(request=ref, req=_request_meta(raw), reply=step[0] if step else "final text",
                              auxiliary=not names, tools=names))
            expected.append(["S1", ref, [500, 30]])
            reply = dict(text="" if step else "Done.", chunk_size=12,
                         tools=[dict(name=step[0], arguments=step[1])] if step else [])
            data = b"".join(chunk for chunk, _ in _openai_sse(reply, "qwen4", 500, 30))
            for old in (b"call_0", b"chatcmpl-mock"):
                data = data.replace(old, old + b"-%d" % len(calls))
            guest.stdin.write(b"sse\n%d\n" % len(data) + data + b"0\n")
            guest.stdin.flush()
        ledger, code = json.loads(line.removeprefix(b"done ")), guest.wait(timeout=60)
finally:
    stop.touch()
cgroups = json.loads(watch.communicate(timeout=10)[0])
image = subprocess.check_output(["docker", "image", "inspect", "-f", "{{.Id}}",
                                 f"agent-sandbox/harness-{harness}:dev"], text=True).strip()
print(json.dumps(dict(run_id=run, harness=harness, image=image, upstream="scripted SSE", usage_check=None,
                      guest_exit=code, ledger_matches=ledger == expected, calls=calls, cgroups=cgroups), indent=1))
