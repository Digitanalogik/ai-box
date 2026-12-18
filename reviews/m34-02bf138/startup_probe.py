"""In-container probe of the pinned dsh image (M3.4) without a model or network.

Usage, as UID 10001 inside the harness image: python3 -I -B startup_probe.py run|dump|dotenv OUT_DIR
  run     Start dsh headless with the flags run.sh passes after the launcher. A loopback stub records
          the shape of each model request and answers HTTP 400. Samples tasks and RSS of all
          processes under /proc every 50 ms (the probe itself adds two or three tasks). Writes
          OUT_DIR/summary.json and OUT_DIR/request-1.json, the first request body.
  dump    Write the composed profile tree (dsh --dump-config) to OUT_DIR/dump.yml.
  dotenv  Plant /workspace/.env and check that run.sh refuses to start.
Never records the virtual key: sk-sbx-* text is redacted and only its presence is reported.
"""
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

PATCH = "/opt/sandbox/harnesses/deepseek/sandbox.cordis.yml"
TASK = "Reply with OK."
KEY_RX = re.compile(r"sk-sbx-[A-Za-z0-9_\-]{20,}")
FIELDS = ("model", "stream", "max_tokens", "max_completion_tokens", "temperature", "top_p", "store",
          "stream_options", "tool_choice", "reasoning_effort")
mode, out = sys.argv[1], sys.argv[2]
env = dict(os.environ, DSH_HOME=tempfile.mkdtemp(prefix="dsh.", dir="/tmp"))
dsh = ["/usr/local/bin/dsh", "--profile", "headless", "--patch", PATCH]


def redact(data):
    return KEY_RX.sub("[REDACTED]", data.decode("utf-8", "replace"))


def emit(summary, name):
    with open(os.path.join(out, name), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1, sort_keys=True)
    print(json.dumps(summary, indent=1, sort_keys=True))


if mode == "dump":
    with open(os.path.join(out, "dump.yml"), "wb") as handle:
        done = subprocess.run([*dsh, "--dump-config"], env=env, stdout=handle, stderr=subprocess.PIPE, timeout=180)
    emit({"rc": done.returncode, "stderr": redact(done.stderr)[-1500:]}, "dump.json")
    raise SystemExit(0)

if mode == "dotenv":
    with open("/workspace/.env", "w", encoding="utf-8") as handle:
        handle.write("PROBE_ONLY=1\n")
    homes = len([n for n in os.listdir("/tmp") if n.startswith("dsh.")])
    done = subprocess.run(["/opt/sandbox/harnesses/deepseek/run.sh", TASK], capture_output=True, timeout=60)
    emit({"rc": done.returncode, "stdout": redact(done.stdout)[-600:], "stderr": redact(done.stderr)[-600:],
          "new_dsh_homes": len([n for n in os.listdir("/tmp") if n.startswith("dsh.")]) - homes}, "dotenv.json")
    raise SystemExit(0)

requests, t0 = [], time.monotonic()


class Stub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(size) if 0 < size <= 1 << 22 else b""
        auth = self.headers.get("Authorization") or ""
        meta = {"ms": round((time.monotonic() - t0) * 1000), "method": self.command, "path": self.path,
                "bytes": len(body), "bearer_is_virtual_key": bool(KEY_RX.fullmatch(auth.removeprefix("Bearer "))),
                "key_in_body": bool(KEY_RX.search(body.decode("utf-8", "replace"))),
                "headers": sorted(h.lower() for h in self.headers if h.lower() != "authorization")}
        try:
            req = json.loads(body)
            messages = req.get("messages") or []
            meta.update({k: req.get(k) for k in FIELDS}, fields=sorted(req), roles=[m.get("role") for m in messages],
                        system_chars=sum(len(m["content"]) for m in messages
                                         if m.get("role") == "system" and isinstance(m.get("content"), str)),
                        tools=sorted(t.get("function", {}).get("name", "?") for t in req.get("tools") or []))
        except (ValueError, AttributeError, TypeError):
            meta["fields"] = None
        if not requests:
            with open(os.path.join(out, "request-1.json"), "w", encoding="utf-8") as handle:
                handle.write(redact(body))
        requests.append(meta)
        data = b'{"error":{"message":"probe stub","type":"invalid_request_error","code":"probe"}}'
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = reply


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
env.update(OPENAI_BASE_URL=f"http://127.0.0.1:{server.server_address[1]}/v1", OPENAI_MODEL="coder")
argv = [*dsh, "--permission-mode", "danger-full-access", "--approval-policy", "never", "--", TASK]
with open("/tmp/probe.out", "w+b") as stdout, open("/tmp/probe.err", "w+b") as stderr:
    proc = subprocess.Popen(argv, env=env, cwd="/workspace", stdout=stdout, stderr=stderr)
    tasks_max = rss_max = 0
    while proc.poll() is None and time.monotonic() - t0 < 240:
        tasks = rss = 0
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                tasks += len(os.listdir(f"/proc/{pid}/task"))
                with open(f"/proc/{pid}/status", encoding="utf-8") as status:
                    rss += sum(int(line.split()[1]) for line in status if line.startswith("VmRSS:"))
            except OSError:
                pass
        tasks_max, rss_max = max(tasks_max, tasks), max(rss_max, rss)
        time.sleep(0.05)
    timed_out = proc.poll() is None
    if timed_out:
        proc.kill()
    rc = proc.wait()
    stdout.seek(0)
    stderr.seek(0)
    answer, diagnostics = stdout.read(), stderr.read()
server.shutdown()
home = env["DSH_HOME"]
home_files = [os.path.join(b, f) for b, _, fs in os.walk(home) for f in fs]
emit({"rc": rc, "timed_out": timed_out, "elapsed_ms": round((time.monotonic() - t0) * 1000),
      "first_request_ms": requests[0]["ms"] if requests else None, "requests": requests,
      "tasks_max": tasks_max, "rss_max_kib": rss_max, "stdout_bytes": len(answer),
      "stderr_tail": redact(diagnostics)[-1500:], "workspace_entries": sorted(os.listdir("/workspace")),
      "dsh_home_files": len(home_files), "dsh_home_bytes": sum(os.path.getsize(p) for p in home_files),
      "startup_logs": sorted(os.listdir(os.path.join(home, "logs"))) if os.path.isdir(os.path.join(home, "logs")) else []},
     "summary.json")
