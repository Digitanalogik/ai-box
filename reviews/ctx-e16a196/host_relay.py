"""Host: run the real relay against a real run VM, with scripted replies in place of Radiance (no model or GPU).

Usage from the source root, with the same revision in the VM at /root/p21:
  PYTHONPATH=. python3 -B reviews/ctx-e16a196/host_relay.py VM HARNESS RUN_ID --calls N [--suite] \\
      [--timeout-s N] [--pace-s S] [--hang model|tool]

scripted_context.py plays the host itself, so it never ran run_pi (CTX-03). Here run_pi is unchanged and only its HTTP
client is replaced, inside this process. Every task gets N calls and the last one is plain text. With --hang, the last
call gets no answer, or its command never ends. Declared usage is one token each way, so the call limit is reached
before the budget. Prints metadata only.
"""
import argparse
import collections
import io
import json
import os
import subprocess
import time
from unittest import mock

from mockllm.mock_llm import _openai_json, _openai_sse
from scripted_context import shell_call
from tools import m2_d1_spike as spike

IN_VM = """
import glob, json, os, sqlite3, subprocess, sys
card = f"out/benchmark/{sys.argv[1]}/scorecard.json"
data, state = json.load(open(card)), max(glob.glob("out/benchmark-state/run-*"), key=os.path.getmtime)
size = lambda name: max(os.path.getsize(p) for p in glob.glob(f"{state}/runs/*/control/{name}"))
keys = [row[0] for p in glob.glob(f"{state}/runs/*/control/gateway.db") for row in sqlite3.connect(p).execute("SELECT revoked FROM keys")]
fields = ("scenario", "run_exit_status", "export_decision", "llm_requests", "blocked_policy_attempts")
ran = {s: round((p["harness_exited"] - p["harness_started"]) / 1000, 1) for s, p in data["claims"]["phases"].items()}
print(json.dumps(dict(records=[{k: r.get(k) for k in fields} for r in data["records"]], harness_s=ran, keys=len(keys), keys_not_revoked=keys.count(None),
    containers_left=len(subprocess.check_output(["docker", "ps", "-aq"], text=True).split()), scorecard_bytes=os.path.getsize(card),
    largest_audit_log_bytes=size("gateway_audit.jsonl"), largest_collector_db_bytes=size("collector.db"))))
"""


def service(args):
    class Service:
        """Stands in for http.client.HTTPConnection. Nothing leaves this process."""
        def __init__(self, *_args, **_kwargs):
            self.status = 200

        def request(self, _method, _path, body, _headers):
            self.body = json.loads(body)

        def getresponse(self):
            turn = sum(m["role"] == "tool" for m in self.body["messages"]) + 1
            time.sleep(args.pace_s)
            if turn >= args.calls and args.hang == "model":
                time.sleep(args.timeout_s + 30)
                raise TimeoutError("timed out")
            stuck = turn >= args.calls and args.hang == "tool"
            command = "sleep 3600" if stuck else f"echo step-{turn}" if turn < args.calls else None
            reply = dict(text="" if command else "Done.", chunk_size=4096,
                         tools=[shell_call(self.body["tools"], command)] if command else [])
            self.stream = bool(self.body.get("stream"))
            data = (b"".join(chunk for chunk, _ in _openai_sse(reply, "qwen4", 1, 1)) if self.stream
                    else json.dumps(_openai_json(reply, "qwen4", 1, 1)).encode())
            self.data = io.BytesIO(data.replace(b"call_0", b"call_0-%d" % turn))
            return self

        def getheader(self, _name, _default=""):
            return "text/event-stream" if self.stream else "application/json"

        def read1(self, size):
            return self.data.read(size)

        def close(self):
            pass
    return Service


def main():
    parser = argparse.ArgumentParser()
    for name in ("vm", "harness", "run_id"):
        parser.add_argument(name)
    parser.add_argument("--calls", type=int, required=True)
    parser.add_argument("--suite", action="store_true")
    parser.add_argument("--timeout-s", type=int, default=spike.TIMEOUT_S)
    parser.add_argument("--pace-s", type=float, default=0.0)
    parser.add_argument("--hang", choices=("model", "tool"))
    args = parser.parse_args()
    with (mock.patch.dict(os.environ, AIZEN_API_KEY="sk-scripted-not-real"), mock.patch.object(spike, "_radiance", return_value=None),
          mock.patch("http.client.HTTPConnection", service(args))):
        try:
            ledger = spike.run_pi(args.run_id, args.suite, args.vm, args.harness, 10_000_000, args.calls, args.timeout_s)
        except spike.SessionAborted as exc:
            ledger = exc.ledger
    rows = ledger["requests"]
    last_line = b"done " + json.dumps([[r["scenario"], r["request"], r["tokens"]] for r in rows]).encode() + b"\n"
    host = dict(matched=ledger["matched"], error=ledger.get("error"), calls=dict(collections.Counter(r["scenario"] for r in rows)),
                limits=ledger["limits"], last_line_bytes=len(last_line), call_in_flight=ledger.get("inflight") is not None)
    in_vm = subprocess.run(["incus", "exec", "-T", "--cwd", "/root/p21", args.vm, "--", "python3", "-c", IN_VM, args.run_id],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    print(json.dumps(dict(options=vars(args), host=host, vm=json.loads(in_vm.stdout or "null"), vm_error=in_vm.stderr[-300:] or None)))


if __name__ == "__main__":
    main()
