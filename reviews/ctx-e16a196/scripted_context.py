"""VM root: grow one harness's conversation to a large context with scripted replies (no model, GPU or network).

Usage from the source root in the VM:
  DOCKER_HOST=unix:///var/run/docker.sock PYTHONPATH=. python3 -Bu reviews/ctx-e16a196/scripted_context.py \\
      HARNESS RUN_ID [--budget-tokens N] [--timeout-s N] [--target-bytes N] [--block-lines N] [--pace-s S]

Each reply adds a block of numbered text and one harmless shell command, so the harness resends a
longer history every turn. Once a request reaches the target, the script fixes the S1 source through
the shell, runs the tests and stops. The reply depends only on the request, so a shortened history, a
summary request or a retry shows up in the call list. A summary request ends in a user message that asks
for a summary. Once that summary comes back in the history, the script goes straight to the fix. Requests
without tools or streaming count as auxiliary and get plain text. --pace-s delays each reply, to imitate
a slower model. Declared usage is one token per four bytes. Prints metadata only.
"""
import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

from gateway.server import load_config
from mockllm.mock_llm import _openai_json, _openai_sse
from tools.m2_d1_spike import BUDGET_TOKENS, TIMEOUT_S, _qwen_body, _request_meta

SHELLS = ("bash", "shell", "terminal")
FIX = ("python3 - <<'PY'\nfrom pathlib import Path\np = Path('/workspace/textkit/normalize.py')\n"
       "s = p.read_text()\np.write_text(s.replace('return text.strip()', 'return \" \".join(text.split()).lower()'))\n"
       "print('SOURCE-' + 'FIXED')\nPY")
TEST = "cd /workspace && python -m unittest discover -s tests -v; echo TESTS-''DONE"
SUMMARY = "SUMMARY-DONE: no change was needed so far. Next, fix textkit/normalize.py and run the tests."


def block(turn, lines):
    line = "Note {:03d}-{:04d}: this check of the workspace found nothing that needs a change.\n"
    return "".join(line.format(turn, i) for i in range(lines))


def text_of(message):
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


def plan(body, size, target, lines):
    """(kind, text, shell command or None), decided from the request alone."""
    if not body.get("tools") or not body.get("stream"):
        return "auxiliary", "Done.", None
    results = [text_of(m) for m in body["messages"] if m["role"] == "tool"]
    last = body["messages"][-1]
    if results and last["role"] == "user" and "summary" in text_of(last).lower():  # Goose adds other notes
        return "summary", SUMMARY, None
    if any("TESTS-DONE" in r for r in results):
        return "final", "Done.", None
    if any("SOURCE-FIXED" in r for r in results):
        return "test", "", TEST
    if size >= target or any("SUMMARY-DONE" in text_of(m) for m in body["messages"]):
        return "fix", "", FIX
    return "grow", block(len(results), lines), f"echo step-{len(results)}"


def shell_call(tools, command):
    tool = next(t["function"] for t in tools if t["function"]["name"] in SHELLS)
    schema = tool.get("parameters") or {}
    args = {k: "Run a command" for k in schema.get("required", []) if schema["properties"][k].get("type") == "string"}
    return dict(name=tool["name"], arguments=dict(args, command=command))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("harness")
    parser.add_argument("run_id")
    parser.add_argument("--budget-tokens", type=int, default=BUDGET_TOKENS)
    parser.add_argument("--timeout-s", type=int, default=TIMEOUT_S)
    parser.add_argument("--target-bytes", type=int, default=440_000)
    parser.add_argument("--block-lines", type=int, default=640, help="text per reply, 78 bytes a line")
    parser.add_argument("--pace-s", type=float, default=0.0)
    args = parser.parse_args()
    limits, calls, expected = load_config()["limits"], [], []
    stop = Path(f"/tmp/{args.run_id}-stop")
    watch = subprocess.Popen(["python3", "-B", "reviews/88e5744-live/cg_watch.py", str(stop)], stdout=subprocess.PIPE)
    cmd = ["python3", "-Bu", "tools/m2_d1_spike.py", "pi", "--guest", "--harness", args.harness, "--run-id",
           args.run_id, "--budget-tokens", str(args.budget_tokens), "--timeout-s", str(args.timeout_s)]
    start = time.monotonic()
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as guest:
            while not (line := guest.stdout.readline(1 << 20)).startswith(b"done "):
                if not line or len(calls) >= 1000:  # the largest --max-calls
                    raise SystemExit(f"guest stopped or exceeded 1000 calls after {len(calls)} calls")
                _, rid, size = line.split()
                raw, _, stream = _qwen_body(guest.stdout.read(int(size)), limits)
                body = json.loads(raw)
                kind, text, command = plan(body, len(raw), args.target_bytes, args.block_lines)
                usage = [len(raw) // 4, max(1, min(2048, len(text) // 4))]
                ref = hashlib.sha256(rid).hexdigest()[:16]
                calls.append(dict(request=ref, kind=kind, at_s=round(time.monotonic() - start, 2),
                                  declared_usage=usage, **_request_meta(raw)))
                expected.append(["S1", ref, usage])
                reply = dict(text=text, chunk_size=4096, tools=[shell_call(body["tools"], command)] if command else [])
                time.sleep(args.pace_s)
                if stream:
                    data = b"".join(chunk for chunk, _ in _openai_sse(reply, "qwen4", *usage))
                else:
                    data = json.dumps(_openai_json(reply, "qwen4", *usage)).encode()
                for old in (b"call_0", b"chatcmpl-mock"):
                    data = data.replace(old, old + b"-%d" % len(calls))
                guest.stdin.write((b"sse" if stream else b"json") + b"\n%d\n" % len(data) + data + b"0\n")
                guest.stdin.flush()
            ledger, code = json.loads(line.removeprefix(b"done ")), guest.wait(timeout=60)
    finally:
        stop.touch()
    cgroups = json.loads(watch.communicate(timeout=10)[0])
    card = json.loads(Path(f"out/benchmark/{args.run_id}/scorecard.json").read_text())
    record, gateway = card["records"][0], card["claims"]["gateway_calls"].get("S1", [])
    image = subprocess.check_output(["docker", "image", "inspect", "-f", "{{.Id}}",
                                     f"agent-sandbox/harness-{args.harness}:dev"], text=True).strip()
    print(json.dumps(dict(
        run_id=args.run_id, harness=args.harness, image=image, upstream="scripted SSE", options=vars(args),
        guest_exit=code, ledger_matches=ledger == expected, calls=calls,
        refused_before_dispatch=sum(not e["dispatched"] for e in gateway), controls=record["blocked_policy_attempts"],
        outcome={k: record.get(k) for k in ("run_exit_status", "independent_tests_passed", "export_decision", "llm_requests")},
        cgroups=cgroups), indent=1))


if __name__ == "__main__":
    main()
