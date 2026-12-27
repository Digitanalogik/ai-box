"""M2.2/M2.3 gVisor experiments and P2.1 offline Pi lab with host Qwen4."""
from __future__ import annotations

import argparse, json, os, platform, re, shutil, statistics, subprocess, sys, tempfile, time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark import fixtures
from gateway.models import MODELS, NEUTRAL
from images.harnesses import registry
from lab.vm0.evidence import NUMBERS, classify_pair
from orchestrator.docker_driver import (
    COMMON_OUTPUT, DEFAULT_MEMORY_MIB, LONGEST_REPLY_S, MAX_BUDGET_TOKENS, MAX_MEMORY_MIB, MAX_TIMEOUT_S, MIN_MEMORY_MIB, RELAY_LIMITS)
from sensor.gvisor.seccheck_receiver import SeccheckReceiver, parse_trace_list
from tools.gemini_bridge import ChatToGeminiStream, gemini_request_to_chat

SESSION_TPL, CONFIG_TPL, CANARY_C = (ROOT / p for p in (
    "lab/vm0/session.template.json", "lab/vm0/config.template.json", "lab/vm0/canary.c"))
RUNSC_STATE = Path("/tmp/m2-runsc-state")  # shared --root: gVisor bind-mounts <root>/null-netns

WORKLOAD_SH = """set -eu
rm -rf /workspace/repo && mkdir -p "$HOME" /workspace/repo/pkg /workspace/repo/tests && cd /workspace/repo
git init -q && git config user.email b@sandbox.local && git config user.name Bench
printf '' > pkg/__init__.py
printf 'def fib(n):\\n a,b=0,1\\n for _ in range(n): a,b=b,a+b\\n return a\\n' > pkg/calc.py
printf 'import pytest\\nfrom pkg.calc import fib\\n@pytest.mark.parametrize("n,w",[(0,0),(1,1),(10,55),(20,6765)]*6)\\ndef test_fib(n,w): assert fib(n)==w\\n' > tests/test_calc.py
git add -A && git commit -q -m init
echo note >> README.md && git status --short >/dev/null && git add README.md && git commit -q -m note
git log --oneline -n 2 >/dev/null && python3 -B -m pytest -q
if [ "${WAIT_EOF:-0}" = "1" ]; then echo READY; cat >/dev/null; fi
"""


def _arch() -> str:
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"): return "amd64"
    if m in ("aarch64", "arm64"): return "arm64"
    raise RuntimeError(f"unsupported arch: {m}")


def _run(cmd: list[str], timeout: int = 15) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)


def _write_session(path: Path, endpoint: str, arch: str) -> None:
    _, _, t_no, ft_no = NUMBERS[arch]
    path.write_text(
        SESSION_TPL.read_text(encoding="utf-8").replace("@TRUNCATE@", str(t_no))
        .replace("@FTRUNCATE@", str(ft_no)).replace("@ENDPOINT@", endpoint), encoding="utf-8")


def _rm_cid(rt: str, st: Path, cid: str) -> None:
    subprocess.run([rt, "--root", str(st), "delete", "--force", cid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _run_traced_audit(runsc: str, cmd: list[str], cid: str, sock: Path,
                      wait_ready, *, decode_frames: bool, keep_frames: bool) -> dict:
    with SeccheckReceiver(sock, decode_frames=decode_frames, keep_frames=keep_frames) as rx:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        trace_info, rcs, ready = {"raw": "", "parsed": False}, [None, None, None], False
        try:
            ready = bool(wait_ready(rx, proc))
            time.sleep(0.1)
            if proc.poll() is None:
                p_rc = _run([runsc, "--root", str(RUNSC_STATE), "pause", cid], 5).returncode
                tl = _run([runsc, "--root", str(RUNSC_STATE), "trace", "list", cid], 5)
                time.sleep(0.05)
                r_rc = _run([runsc, "--root", str(RUNSC_STATE), "resume", cid], 5).returncode
                rcs, trace_info = [p_rc, tl.returncode, r_rc], parse_trace_list(tl.stdout + "\n" + tl.stderr)
            if proc.stdin is not None:
                proc.stdin.close()
                proc.stdin = None
            out, err = proc.communicate(timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            _rm_cid(runsc, RUNSC_STATE, cid)
        return {"rc": proc.returncode, "ready": ready, "rcs": rcs, "trace_list": trace_info,
                "snap": rx.snapshot(), "frames": list(rx.decoded_frames), "out": out, "err": err}


def _run_canary(runsc: str, canary_bin: Path, mode: str, arch: str, *, listen: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"m22-{mode}-") as td:
        base, ro_dir, bundle = Path(td), Path(td) / "ro", Path(td) / "bundle"
        ro_dir.mkdir(mode=0o755)
        (ro_dir / "canary").write_text("ro\n", encoding="utf-8")
        os.chmod(ro_dir / "canary", 0o666)  # world-writable so O_WRONLY tests ro mount (EROFS=30)
        rootfs = bundle / "rootfs"
        for sub in ("proc", "dev", "ro"):
            (rootfs / sub).mkdir(parents=True, exist_ok=True)
        shutil.copy2(canary_bin, rootfs / "canary")
        os.chmod(rootfs / "canary", 0o755)
        (bundle / "config.json").write_text(
            CONFIG_TPL.read_text(encoding="utf-8").replace("@MODE@", mode)
            .replace("@ROOTFS@", str(rootfs)).replace("@RO@", str(ro_dir)), encoding="utf-8")
        sock, sess, cid = base / "seccheck.sock", base / "session.json", uuid4().hex + uuid4().hex
        _write_session(sess, str(sock), arch)
        cmd = [runsc, "--root", str(RUNSC_STATE), "--network=none",
               "--pod-init-config", str(sess), "run", "--bundle", str(bundle), cid]
        if not listen:
            res = _run(cmd, 15)
            _rm_cid(runsc, RUNSC_STATE, cid)
            return {"case": "outage_refusal", "ignore_setup_error": False, "returncode": res.returncode,
                    "refused_startup": res.returncode != 0, "stderr": res.stderr.strip()[:400]}
        res = _run_traced_audit(
            runsc, cmd, cid, sock,
            lambda rx, p: rx.wait_for(lambda r: p.poll() is not None or sum(
                1 for _, l, f, e in r.decoded_frames if e is None and l == "SYSCALL_CLOSE" and f and f.get("phase") == "exit"
            ) >= 2, timeout_s=8.0), decode_frames=True, keep_frames=True)
        return {"case": mode, "cid": cid, "canary_exit_code": res["rc"], "markers_reached": res["ready"],
                "pause_list_resume_rc": res["rcs"], "trace_list": res["trace_list"],
                "classify_pair": classify_pair(res["frames"], arch, cid),
                "receiver": res["snap"], "stderr": res["err"].strip()[:300], "stdout": res["out"].strip()[:200]}


def run_m22(runsc: str) -> dict:
    arch = _arch()
    RUNSC_STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="m22-bin-") as bd:
        canary_bin = Path(bd) / "canary"
        subprocess.run(["gcc", "-O2", "-static", "-o", str(canary_bin), str(CANARY_C)], check=True)
        outage = _run_canary(runsc, canary_bin, "idle", arch, listen=False)
        idle = _run_canary(runsc, canary_bin, "idle", arch, listen=True)
        erofs = _run_canary(runsc, canary_bin, "erofs", arch, listen=True)
    return {
        "stage": "M2.2", "arch": arch, "runsc": runsc, "results": [outage, idle, erofs],
        "summary": {
            "outage_refused": outage["refused_startup"], "idle_exit_ok": idle["canary_exit_code"] == 0,
            "erofs_exit_errno30": erofs["canary_exit_code"] == 30,
            "erofs_externally_observed": len(erofs["receiver"]["erofs_events"]) >= 1,
            "idle_classify_pair": idle["classify_pair"], "erofs_classify_pair": erofs["classify_pair"],
            "any_drops": any(r["receiver"]["max_header_dropped"] > 0 or (r["trace_list"].get("dropped_max") or 0) > 0 for r in (idle, erofs)),
            "any_decode_errors": any(r["receiver"]["decode_error_count"] > 0 for r in (idle, erofs)),
        },
    }


def _workload_cfg(rootfs: Path, workspace: Path, *, wait_eof: bool) -> dict:
    return {
        "ociVersion": "1.0.2", "hostname": "m23-bench", "root": {"path": str(rootfs), "readonly": True},
        "process": {
            "terminal": False, "user": {"uid": 10001, "gid": 10001},
            "args": ["/bin/sh", "-c", WORKLOAD_SH], "cwd": "/workspace", "noNewPrivileges": True,
            "env": ["PATH=/usr/local/bin:/usr/bin:/bin", "HOME=/tmp/sandbox-home", "TMPDIR=/tmp",
                    "PYTHONDONTWRITEBYTECODE=1", "GIT_CONFIG_NOSYSTEM=1",
                    "GIT_CONFIG_GLOBAL=/tmp/sandbox-home/.gitconfig", f"WAIT_EOF={'1' if wait_eof else '0'}"],
            "capabilities": {k: [] for k in ("bounding", "effective", "inheritable", "permitted", "ambient")},
        },
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc"},
            {"destination": "/dev", "type": "tmpfs", "source": "tmpfs", "options": ["nosuid", "mode=755", "size=65536k"]},
            {"destination": "/tmp", "type": "tmpfs", "source": "tmpfs", "options": ["nosuid", "nodev", "mode=1777", "size=131072k"]},
            {"destination": "/workspace", "type": "bind", "source": str(workspace), "options": ["rbind", "rw"]},
        ],
        "linux": {"namespaces": [{"type": t} for t in ("pid", "ipc", "uts", "mount", "network")]},
    }


def run_m23(runsc: str, image: str, repeats: int, *, decode_frames: bool) -> dict:
    arch, runc = _arch(), shutil.which("runc")
    if not runc:
        raise RuntimeError("runc not found in PATH")
    RUNSC_STATE.mkdir(parents=True, exist_ok=True)
    dk = _run(["docker", "run", "--rm", "--runtime=runsc", "--network=none", "--entrypoint", "/bin/sh",
               image, "-c", "git --version && pytest --version && python3 -c 'print(42)'"], 30)
    docker_smoke = {"ok": dk.returncode == 0, "rc": dk.returncode, "stdout": dk.stdout.strip()[:200], "stderr": dk.stderr.strip()[:200]}
    with tempfile.TemporaryDirectory(prefix="m23-bench-") as td:
        base, rootfs, workspace, bundle = Path(td), Path(td) / "rootfs", Path(td) / "workspace", Path(td) / "bundle"
        rootfs.mkdir()
        dcid = subprocess.check_output(["docker", "create", image, "/bin/true"], text=True).strip()
        try:
            p1 = subprocess.Popen(["docker", "export", dcid], stdout=subprocess.PIPE)
            p2 = subprocess.Popen(["tar", "-C", str(rootfs), "-xf", "-"], stdin=p1.stdout)
            assert p1.stdout is not None
            p1.stdout.close()
            if p2.wait() != 0 or p1.wait() != 0:
                raise RuntimeError("docker export / tar extract failed")
        finally:
            subprocess.run(["docker", "rm", "-f", dcid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        workspace.mkdir(mode=0o777)
        os.chown(workspace, 10001, 10001)
        bundle.mkdir()
        (bundle / "config.json").write_text(json.dumps(_workload_cfg(rootfs, workspace, wait_eof=False)), encoding="utf-8")
        timings: dict[str, list[float]] = {"runc": [], "runsc_plain": [], "runsc_seccheck": []}
        seccheck_runs: list[dict] = []
        for mode in ("runc", "runsc_plain", "runsc_seccheck"):
            for i in range(repeats):
                cid, rt = f"m23-{mode}-{i}-{uuid4().hex[:8]}", (runc if mode == "runc" else runsc)
                st = (base / f"st-runc-{i}") if mode == "runc" else RUNSC_STATE
                st.mkdir(exist_ok=True)
                if mode == "runsc_seccheck":
                    sock, sess = base / f"sc-{i}.sock", base / f"sess-{i}.json"
                    _write_session(sess, str(sock), arch)
                    cmd = [runsc, "--root", str(st), "--network=none", "--pod-init-config", str(sess), "run", "--bundle", str(bundle), cid]
                    with SeccheckReceiver(sock, decode_frames=decode_frames, keep_frames=False) as rx:
                        t0 = time.monotonic()
                        res = _run(cmd, 60)
                        dt = (time.monotonic() - t0) * 1000.0
                        time.sleep(0.05)
                        seccheck_runs.append({"iter": i, "wall_ms": round(dt, 1), **rx.snapshot()})
                else:
                    t0 = time.monotonic()
                    res = _run([rt, "--root", str(st), *([] if mode == "runc" else ["--network=none"]), "run", "--bundle", str(bundle), cid], 60)
                    dt = (time.monotonic() - t0) * 1000.0
                _rm_cid(rt, st, cid)
                if res.returncode != 0:
                    raise RuntimeError(f"{mode} iter {i} failed (rc={res.returncode}): out={res.stdout[:200]!r} err={res.stderr[:200]!r}")
                timings[mode].append(dt)
        (bundle / "config.json").write_text(json.dumps(_workload_cfg(rootfs, workspace, wait_eof=True)), encoding="utf-8")
        sock, sess, cid = base / "sc-a.sock", base / "sess-a.json", f"m23-a-{uuid4().hex[:8]}"
        _write_session(sess, str(sock), arch)
        audit = _run_traced_audit(
            runsc, [runsc, "--root", str(RUNSC_STATE), "--network=none", "--pod-init-config", str(sess), "run", "--bundle", str(bundle), cid],
            cid, sock, lambda _rx, p: any(ln.strip() == "READY" for ln in p.stdout), decode_frames=decode_frames, keep_frames=False)
    stats = {k: {"p50_ms": round(statistics.median(v), 1),
                 "p95_ms": round(sorted(v)[min(len(v) - 1, int(round((len(v) - 1) * 0.95)))], 1),
                 "samples_ms": [round(x, 1) for x in v]} for k, v in timings.items()}
    bp50, bp95 = stats["runc"]["p50_ms"] or 1.0, stats["runc"]["p95_ms"] or 1.0
    return {
        "stage": "M2.3", "arch": arch, "image": image, "repeats": repeats, "decode_frames": decode_frames,
        "docker_runsc_smoke": docker_smoke, "timings": stats,
        "overhead_vs_runc": {"runsc_plain_p50_x": round(stats["runsc_plain"]["p50_ms"] / bp50, 2),
                             "runsc_seccheck_p50_x": round(stats["runsc_seccheck"]["p50_ms"] / bp50, 2),
                             "runsc_seccheck_p95_x": round(stats["runsc_seccheck"]["p95_ms"] / bp95, 2)},
        "seccheck_runs": seccheck_runs,
        "trace_list_audit": {"pause_list_resume_rc": audit["rcs"], "trace_list": audit["trace_list"], "receiver": audit["snap"]},
    }


# Harnesses the host relay may run. Each needs its wrapper image in the run VM.
RELAY_HARNESSES = ("pi", "hermes", "opencode", "goose", "deepseek", "vibe", "cline", "qwen-code", "codex",
                   "claude-bare", "claude-normal", "antigravity")
# Per-task limits of a single run. A larger task raises them on the command line, and the host ledger
# records the values used. The budget reserves one token per request byte and the whole output that the
# client asks for, which for Pi is up to 262,144 tokens in every call.
BUDGET_TOKENS, MAX_CALLS, TIMEOUT_S = 2_000_000, 32, 600
# Tokens and seconds for one reply (ADR-0012). Pi may use its whole window (ADR-0015): a client gets that only after a
# test of such a long reply. The gateway waits a little longer than either time, so the host decides.
RESPONSE_S = 600
REPLY = dict(output=COMMON_OUTPUT, response_s=RESPONSE_S)
OWN_REPLY = {"pi": dict(output=262_144, response_s=LONGEST_REPLY_S)}
# Seconds that the guest needs besides the client. The verifier alone may take 75 when the agent's program hangs.
AROUND_S = 180


def _pi_guest(run_id, scenarios, harness="pi", budget=BUDGET_TOKENS, timeout=TIMEOUT_S, model="qwen4", memory=DEFAULT_MEMORY_MIB):
    """Private, one-run gateway endpoint. Stdout carries only framed requests."""
    import threading
    from http.server import BaseHTTPRequestHandler
    from benchmark.runner import BenchmarkConfig, run_benchmark
    from gateway.server import publish_unix_server

    allowed_paths = {wire.path for wire in WIRES.values()} | {
        f"/v1beta/models/{model}:streamGenerateContent?alt=sse",
    }

    class Adapter(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if (self.path not in allowed_paths
                    or any(h in self.headers for h in ("Authorization", "x-api-key", "x-goog-api-key"))):
                return self.send_error(403)
            size = int(self.headers["Content-Length"])
            if not 0 < size <= RELAY_LIMITS["max_request_bytes"]:
                return self.send_error(413)
            body = self.rfile.read(size)
            if len(body) != size:
                return self.send_error(400)
            prefix = f"{self.headers['X-Task-ID']} {self.headers['X-Request-ID']} {size}\n"
            with lock:
                sys.stdout.buffer.write(prefix.encode() + body)
                sys.stdout.buffer.flush()
                kind = sys.stdin.buffer.readline(8)
                if kind not in (b"sse\n", b"json\n"):
                    return self.send_error(502)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream" if kind == b"sse\n" else "application/json")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    line = sys.stdin.buffer.readline(8)
                    if not line:
                        return  # never synthesize a complete response on pipe failure
                    n = int(line)
                    data = sys.stdin.buffer.read(n)
                    if len(data) != n:
                        return
                    try:
                        self.wfile.write(b"%x\r\n%s\r\n" % (n, data))
                    except OSError:
                        sys.stdout.buffer.write(b"cancel\n")
                        sys.stdout.buffer.flush()
                        return
                    if not n:
                        return

    lock = threading.Lock()
    with tempfile.TemporaryDirectory() as tmp:
        path = tmp + "/model.sock"
        with publish_unix_server(path, Adapter) as relay:
            threading.Thread(target=relay.serve_forever, daemon=True).start()
            base = f"out/benchmark/{run_id}/scorecard"
            outcome = run_benchmark(BenchmarkConfig(
                base + ".json", base + ".html", harness=harness, data_class="internal", model=model,
                upstream_model=model, pi_socket=path, seccheck=True, timeout_s=timeout, budget_tokens=budget,
                run_id=run_id, scenarios=scenarios, memory_mib=memory))
            relay.shutdown()
    # Reconcile the same sanitized, ID-deduplicated measurements we publish.
    calls = [[scenario, call["request"], call["tokens"]]
             for scenario, events in outcome.dossier["claims"]["gateway_calls"].items()
             for call in events if call["dispatched"]]
    print("done " + json.dumps(calls), flush=True)


def _host_body(raw, limits, model, rebuild, settings):
    """Rebuild one guest request for the model the operator chose, with the sampling of that model (ADR-0013). Check its
    content again and bound its cost. `settings(body, cap)` adds the protocol's own names for the output limit and the level."""
    from gateway.server import scan_and_redact_body, strict_json_loads
    request = strict_json_loads(raw)
    if request.get("model") != model:
        raise ValueError("unexpected model")
    body, cap = rebuild(request, limits)
    body.update(MODELS[model].sampling, model=model)
    settings(body, cap)
    body, findings, _ = scan_and_redact_body(body)
    if findings:
        raise ValueError("host content check failed")
    encoded = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
    items = body["input"] if "input" in body else body["messages"]
    return encoded, len(encoded) + 16 * len(items) + cap, bool(body.get("stream"))


def _qwen_body(raw, limits, model="qwen4", reasoning=None):
    """Chat. A reasoning level overrides the client's, like sampling. The same holds for the other protocols."""
    from gateway.server import rebuild_openai

    def settings(body, cap):
        body["max_tokens"] = cap
        if reasoning is not None:
            body["reasoning_effort"] = reasoning
        if body.get("stream"):
            body["stream_options"] = {"include_usage": True}
    return _host_body(raw, limits, model, rebuild_openai, settings)


def _sampling_meta(req):
    """The sampling of a host-built request. None means that the default of the model service applied."""
    return {k: req.get(k) for k in (*NEUTRAL, "seed")}


def _request_meta(body):
    """Sampling and size of the host-built Chat or Messages request."""
    req = json.loads(body)
    level = req.get("reasoning_effort") or (req.get("output_config") or {}).get("effort")
    return dict(bytes=len(body), messages=len(req["messages"]), tools=len(req.get("tools") or ()),
                max_tokens=req["max_tokens"], stream=bool(req.get("stream")),
                reasoning_effort=level, **_sampling_meta(req))


def _responses_body(raw, limits, model="qwen4", reasoning=None):
    from gateway.server import rebuild_responses

    def settings(body, cap):
        body["max_output_tokens"] = cap
        if reasoning is not None:
            body["reasoning"] = dict(body.get("reasoning") or {}, effort=reasoning)
    return _host_body(raw, limits, model, rebuild_responses, settings)


def _messages_body(raw, limits, model="qwen4", reasoning=None):
    from gateway.server import rebuild_anthropic

    def settings(body, cap):
        body["max_tokens"] = cap
        if reasoning is not None:
            body.pop("thinking", None)  # the level alone decides, as in a Chat request
            body["output_config"] = {"effort": reasoning}
    return _host_body(raw, limits, model, rebuild_anthropic, settings)


def _responses_request_meta(body):
    """Count callable functions in the rebuilt request, including those inside a namespace."""
    req = json.loads(body)
    names = [fn["name"] for tool in req.get("tools", ())
             for fn in (tool["tools"] if tool["type"] == "namespace" else (tool,))]
    return dict(bytes=len(body), input_items=len(req["input"]), tools=len(names),
                tool_names=sorted({n if n in registry.CODEX_TOOL_NAMES else "other" for n in names}),
                max_output_tokens=req["max_output_tokens"], stream=bool(req.get("stream")),
                reasoning_effort=(req.get("reasoning") or {}).get("effort"), **_sampling_meta(req))


def _chat_usage(reply):
    from gateway.server import provider_details
    return [reply["usage"]["prompt_tokens"], reply["usage"]["completion_tokens"]], provider_details(reply)


def _responses_usage(reply):
    """A non-streamed reply still has to report the finish reason the engine counts, or the call never reconciles (C4)."""
    from gateway.server import _responses_usage_details, responses_finish_reasons
    usage = reply["usage"]
    reasons = responses_finish_reasons(reply.get("status"), reply.get("output"), reply.get("incomplete_details"))
    return [usage["input_tokens"], usage["output_tokens"]], dict(_responses_usage_details(usage), finish_reasons=reasons)


def _messages_usage(reply):
    from gateway.server import messages_cached_tokens, messages_finish_reasons, messages_prompt_tokens
    usage = reply["usage"]
    return ([messages_prompt_tokens(usage), usage["output_tokens"]],
            dict(messages_cached_tokens(usage), finish_reasons=messages_finish_reasons(reply.get("stop_reason"))))


class Wire(NamedTuple):
    """How the host relay handles one inference protocol."""
    path: str
    api: str         # the gateway's name for it
    body: Callable   # (raw, limits, model, reasoning) -> (rebuilt body, token reserve, streamed)
    meta: Callable   # rebuilt body -> settings and sizes for the ledger, never content
    usage: Callable  # JSON reply -> ([prompt tokens, output tokens], details)
    translate: Callable | None = None  # optional streaming response translator (e.g. Chat SSE -> Gemini SSE)


WIRES = {"chat": Wire("/v1/chat/completions", "openai", _qwen_body, _request_meta, _chat_usage),
         "responses": Wire("/v1/responses", "responses", _responses_body, _responses_request_meta, _responses_usage),
         "messages": Wire("/v1/messages", "anthropic", _messages_body, _request_meta, _messages_usage),
         "gemini": Wire("/v1/chat/completions", "openai", gemini_request_to_chat, _request_meta, _chat_usage,
                        translate=ChatToGeminiStream)}


def _radiance(path, key, limit=1 << 20):
    """Fixed read-only GET on the local model service; None on any failure."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=30)
    try:
        conn.request("GET", path, headers={"Authorization": "Bearer " + key})
        resp = conn.getresponse()
        data = resp.read(limit)
        return data if resp.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


ENGINE = {"vllm:prompt_tokens_total": "prompt_tokens_total", "vllm:prefix_cache_hits_total": "cached_tokens_total",
          "vllm:generation_tokens_total": "generated_tokens_total",
          "radiance:client_disconnect_total": "disconnects_total"}


def _fleet(key, model="qwen4"):
    """The model's counters and gauges from the service's Prometheus page, plus its health state.
    Engine counters are exact per model and count every client, cut calls included."""
    text, out = (_radiance("/metrics", key) or b"").decode("utf-8", "replace"), {}
    label = re.escape(model)
    pairs = re.findall(rf'(?m)^radiance_fleet_(\w+)\{{model="{label}"\}} ([0-9.eE+-]+)$', text)
    for name, reason, value in re.findall(rf'(?m)^((?:radiance|vllm):\w+)\{{model_name="{label}",engine="0"'
                                          r'(?:,finished_reason="(\w{1,16})")?\} ([0-9.eE+-]+)$', text):
        if name in ENGINE or (reason and name == "vllm:request_success_total"):
            pairs.append((ENGINE.get(name) or f"requests_{reason}_total", value))
    for name, value in pairs:
        try:
            out[name] = float(value)
        except ValueError:
            continue
    try:
        out["state"] = str(json.loads(_radiance("/health", key) or b"{}")["models"][model])[:16]
    except (ValueError, KeyError, TypeError):
        out["state"] = None
    return out


def _provider(key, before, name="qwen4"):
    """Session view of the model service: identity it reports, and counter deltas.
    Self-reported by the service. A failure here never costs the reconciled calls."""
    try:
        after = _fleet(key, name)
        # /props can load a cold model. Keep counter deltas even when identity
        # is unavailable, including final telemetry after an interrupted run.
        model, props, info = {}, {}, {}
        if after.get("state") == "resident":
            model = json.loads(_radiance(f"/v1/models/{name}", key) or b"{}")
            props = json.loads(_radiance(f"/props?model={name}", key) or b"{}")
            info = json.loads(_radiance(f"/server_info?model={name}", key) or b"{}").get("server") or {}
        settings = props.get("default_generation_settings") or {}
        sampling = settings.get("params") or {}
        return dict(
            model_file=os.path.basename(str(props.get("model_path") or model.get("root") or "")) or None,
            max_model_len=model.get("max_model_len"), n_ctx=settings.get("n_ctx"),
            total_slots=props.get("total_slots"), build=props.get("build_info"),
            max_tokens_cap=info.get("max_tokens_cap", "unknown"),  # None: no cap. The service cuts longer replies without a word.
            defaults={k: sampling.get(k) for k in ("temperature", "top_k", "top_p", "min_p", "presence_penalty", "frequency_penalty",
                                                   "repeat_penalty")},
            state_before=before.get("state"), state_after=after.get("state"),
            delta={k: round(after[k] - before[k], 6) for k in after
                   if k.endswith(("_total", "_count", "_sum")) and isinstance(before.get(k), float)},
            after={k: after.get(k) for k in ("model_resident", "vram_bytes", "load_seconds")})
    except Exception as exc:  # noqa: BLE001 - diagnostics only
        return {"error": type(exc).__name__}


def _usage_check(rows, delta):
    """Settle the host's per-call usage against the engine counters. Those count every client of
    the model, so any difference (a cut call, a lost record, another client) leaves it unsettled."""
    host = {"prompt": sum(r["tokens"][0] for r in rows), "generated": sum(r["tokens"][1] for r in rows),
            "cached": sum(r["cached"] or 0 for r in rows)}
    for reason in (f for r in rows for f in r["finish"] or ()):
        host[reason] = host.get(reason, 0) + 1
    names = {"prompt_tokens_total": "prompt", "generated_tokens_total": "generated", "cached_tokens_total": "cached"}
    server = {names.get(k) or k[9:-6]: int(v) for k, v in delta.items()
              if k in names or (k.startswith("requests_") and v)}
    gap = {k: server.get(k, 0) - host.get(k, 0) for k in host.keys() | server.keys()
           if server.get(k, 0) != host.get(k, 0)}
    return dict(host=host, server=server, unaccounted=gap, disconnects=int(delta.get("disconnects_total", 0)),
                settled="prompt" in server and not gap and not delta.get("disconnects_total"))


class SessionAborted(RuntimeError):
    """The session ended early. Carries the host ledger, the only trusted usage record."""

    def __init__(self, reason, ledger):
        super().__init__(reason)
        self.ledger = ledger


def _admit_run_vm(name, env):
    """Admit a disposable run VM: running ephemeral KVM guest, root disk, all other devices masked."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,61}[a-z0-9]", name):
        raise ValueError("invalid VM name")
    vm = json.loads(subprocess.run(["incus", "query", f"local:/1.0/instances/{name}"], env=env,
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
                                   check=True).stdout)
    devices = vm["expanded_devices"]
    root = devices.get("root", {})
    if (vm["type"] != "virtual-machine" or vm["status"] != "Running" or vm["ephemeral"] is not True
            or root.get("type") != "disk" or root.get("path") != "/" or "source" in root
            or any(dev != {"type": "none"} for key, dev in devices.items() if key != "root")
            or any(key.startswith("raw.") for key in vm["expanded_config"])):
        raise ValueError(f"refusing {name}: need a running ephemeral VM with a root disk and no NIC")


def run_pi(run_id, suite, vm, harness="pi", budget=BUDGET_TOKENS, max_calls=MAX_CALLS, timeout=TIMEOUT_S,
           scenarios=None, model="qwen4", reasoning=None, memory=DEFAULT_MEMORY_MIB):
    """Host only. The operator names the VM; Incus must show a disposable, networkless guest.
    No destinations, commands or provider headers come from the VM. `scenarios` overrides `suite`.
    `reasoning` is the thinking level sent with every request. None leaves it to the client and the service.
    `memory` is the limit of the client's container in MiB (ADR-0009)."""
    import hashlib, http.client, select, signal, threading
    from benchmark.runner import _scenario_task_id, parse_scenarios
    from gateway.server import StreamSniffer, load_config, prompt_cache_state
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", run_id):
        raise ValueError("invalid run ID")
    if harness not in RELAY_HARNESSES:
        raise ValueError("invalid harness")
    wire = WIRES[registry.HARNESS_PROTOCOLS[harness]]
    if model not in MODELS or reasoning not in (None, *MODELS[model].levels):
        raise ValueError("invalid model or reasoning level")
    selected = parse_scenarios(scenarios) if scenarios else None
    scenarios = selected or (("S1", "S2", "S3", "S4") if suite else ("S1",))
    tasks = {_scenario_task_id(run_id, harness, s): s for s in scenarios}
    own = OWN_REPLY.get(harness, REPLY)
    limits, response_s = load_config()["limits"] | RELAY_LIMITS | dict(max_tokens_cap=own["output"]), own["response_s"]
    key = os.environ.get("AIZEN_API_KEY")
    if not key:
        raise ValueError("missing host key")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LANG") if k in os.environ}
    vm = vm.removeprefix("local:")
    _admit_run_vm(vm, env)
    cmd = ["incus", "exec", "-T", "--cwd", "/root/p21", f"local:{vm}",
           "--", "timeout", str((timeout + AROUND_S) * len(tasks)), "env", "-u", "LOCAL_AI_API_KEY",
           "DOCKER_HOST=unix:///var/run/docker.sock", "python3", "-Bu", "tools/m2_d1_spike.py",
           "pi", "--guest", "--harness", harness, "--run-id", run_id, "--budget-tokens", str(budget),
           "--timeout-s", str(timeout), "--memory-mib", str(memory), "--model", model] + (["--scenarios", *selected] if selected else ["--suite"] if suite else [])
    seen, rows, before, inflight, failure = set(), [], None, None, None
    remaining = dict.fromkeys(tasks, budget)
    line_limit = 1024 + 64 * max_calls * len(tasks)  # the guest's last line lists every call in under 64 bytes
    # Select the largest AMD device by VRAM, independent of card enumeration.
    devices = [p for p in Path("/sys/class/drm").glob("card[0-9]*/device")
               if (p / "vendor").is_file() and (p / "vendor").read_text().strip() == "0x1002"
               and (p / "mem_info_vram_total").is_file()]
    gpu = max(devices, key=lambda p: int((p / "mem_info_vram_total").read_text()), default=None)
    power = next(iter(gpu.glob("hwmon/hwmon*/power1_average")), None) if gpu else None
    samples, watts, stop, began = [], [], threading.Event(), time.monotonic()

    def sample():
        while gpu and not stop.wait(.2):
            try:
                samples.append((int((gpu / "gpu_busy_percent").read_text()),
                                int((gpu / "mem_info_vram_used").read_text())))
                if power:
                    watts.append(int(power.read_text()) / 1e6)
            except (OSError, ValueError):
                return

    def expired(*_):
        raise TimeoutError("Pi session timed out")

    def discard():
        while child.stdout.read(1 << 16):
            pass

    child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=env)
    old = signal.signal(signal.SIGALRM, expired)
    signal.alarm((timeout + AROUND_S + 15) * len(tasks))
    threading.Thread(target=sample, daemon=True).start()
    try:
        while True:
            header = child.stdout.readline(line_limit)
            if header.startswith(b"done "):
                expected = [[r["scenario"], r["request"], r["tokens"]] for r in rows]
                if (json.loads(header[5:]) != expected or not rows
                        or child.wait(timeout=10) != 0):
                    raise RuntimeError("guest and host audit mismatch")
                break
            match = re.fullmatch(rb"(bmk-[a-z-]{1,16}-s[1-9][ab]?-[a-f0-9]{12}) ([a-f0-9-]{36}) ([0-9]{1,7})\n", header)
            if not match:
                raise RuntimeError("guest closed or invalid frame")
            task, rid, size = (x.decode() for x in match.groups())
            if (task not in tasks or rid in seen or not 0 < int(size) <= limits["max_request_bytes"]
                    or sum(r["scenario"] == tasks[task] for r in rows) >= max_calls):
                raise ValueError("invalid task, repeated request or call limit")
            raw = child.stdout.read(int(size))
            if len(raw) != int(size):
                raise EOFError("short request")
            body, reserve, stream = wire.body(raw, limits, model, reasoning)
            if reserve > remaining[task]:
                raise ValueError("host token limit")
            if before is None:  # first admitted call: the service's state before any dispatch
                before = _fleet(key, model)
            start = time.monotonic()
            inflight = dict(scenario=tasks[task], request=hashlib.sha256(rid.encode()).hexdigest()[:16],
                            relayed_bytes=0, ttft_ms=None, req=wire.meta(body), cache_state="unknown")
            conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=response_s)
            try:
                conn.request("POST", wire.path, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
                resp = conn.getresponse()
                headers_ms = round(1000 * (time.monotonic() - start))
                mime = "text/event-stream" if stream else "application/json"
                if resp.status == 400 and b"context_length_exceeded" in resp.read(1 << 16):
                    raise RuntimeError("model context limit")
                if resp.status != 200 or resp.getheader("Content-Type", "").split(";")[0] != mime:
                    raise RuntimeError(f"model response refused ({resp.status})")
                child.stdin.write(b"sse\n" if stream else b"json\n")
                sniff, data, first = StreamSniffer(wire.api), bytearray(), None
                translator = wire.translate() if (stream and wire.translate is not None) else None
                while part := resp.read1(8192):
                    data.extend(part)
                    if (len(data) > limits["max_response_bytes"] or time.monotonic()-start > response_s
                            or key.encode() in data[-len(part)-len(key):] or select.select([child.stdout], [], [], 0)[0]):
                        raise RuntimeError("response aborted")
                    if stream:
                        sniff.feed(part)
                        if first is None and sniff.saw_first_token:
                            first = round(1000 * (time.monotonic()-start))
                    out_parts = translator.feed(part) if translator is not None else (part,)
                    for out_part in out_parts:
                        child.stdin.write(f"{len(out_part)}\n".encode() + out_part)
                    child.stdin.flush()
                    inflight.update(relayed_bytes=len(data), ttft_ms=first)
                if stream:
                    if not sniff.complete:
                        raise ValueError("missing final SSE usage")
                    if translator is not None:
                        for out_part in translator.finish():
                            child.stdin.write(f"{len(out_part)}\n".encode() + out_part)
                        child.stdin.flush()
                    tokens = [sniff.usage["in"], sniff.usage["out"]]
                    details = dict(sniff.details, finish_reasons=sniff.finish[:8])
                else:
                    tokens, details = wire.usage(json.loads(data))
                if not all(type(t) is int and t >= 0 for t in tokens) or sum(tokens) > reserve:
                    raise ValueError("invalid model usage")
                remaining[task] -= sum(tokens)
                seen.add(rid)
                rows.append(dict(scenario=inflight["scenario"], request=inflight["request"], tokens=tokens,
                                 ttft_ms=first, elapsed_ms=round(1000*(time.monotonic()-start)),
                                 headers_ms=headers_ms, req=inflight["req"],
                                 cache_state=prompt_cache_state(details.get("cached_tokens"), details.get("timings")),
                                 finish=details.get("finish_reasons"), reasoning=details.get("reasoning_tokens"),
                                 cached=details.get("cached_tokens"), server=details.get("timings"),
                                 fingerprint=details.get("fingerprint")))
                inflight = None
                child.stdin.write(b"0\n")
                child.stdin.flush()
            finally:
                conn.close()
    except (Exception, KeyboardInterrupt) as exc:  # keep the ledger: the only trusted usage record
        failure = exc
        if inflight is not None:
            inflight["elapsed_ms"] = round(1000*(time.monotonic()-start))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
        stop.set()
        try:
            child.stdin.close()
        except BrokenPipeError:
            pass
        if child.poll() is None:
            child.terminate()
            # Incus ends, and stops the program in the VM, only when everything that the guest still sends has been read.
            reader = threading.Thread(target=discard, daemon=True)
            reader.start()
            child.wait(timeout=10)
            reader.join(timeout=10)
        child.stdout.close()
    session_s = time.monotonic() - began
    if failure is not None and inflight is not None:
        time.sleep(1)  # let the service count the dropped call before its counters are read
    provider = _provider(key, before, model) if before is not None else None
    ledger = dict(run_id=run_id, harness=harness, model=model, reasoning=reasoning, matched=failure is None, requests=rows, gpu_samples=len(samples),
                  limits=dict(budget_tokens=budget, max_calls=max_calls, timeout_s=timeout, response_s=response_s, memory_limit_mib=memory),
                  provider=provider, gpu_sample_interval_ms=200,
                  usage_check=_usage_check(rows, provider["delta"]) if provider and "delta" in provider else None,
                  gpu_busy_mean_pct=round(statistics.mean(a for a, _ in samples), 2) if samples else None,
                  vram_total_bytes=int((gpu / "mem_info_vram_total").read_text()) if gpu else None,
                  gpu_busy_peak_pct=max((a for a, _ in samples), default=None),
                  vram_peak_bytes=max((b for _, b in samples), default=None), session_s=round(session_s, 1),
                  gpu_mean_w=round(statistics.mean(watts), 1) if watts else None,  # the whole card, idle draw included
                  gpu_wh=round(statistics.mean(watts) * session_s / 3600, 3) if watts else None)
    if failure is not None:
        reason = f"{type(failure).__name__}: {failure}"
        ledger.update(error=re.sub(r"[^ -~]", "?", reason)[:160], inflight=inflight)
        raise SessionAborted(reason, ledger) from failure
    return ledger


def _int_in(low, high):
    """argparse type: an integer within a closed range."""
    def parse(text):
        value = int(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value
    return parse


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("pi", help="one harness with seccheck and a host model in the offline lab")
    pi.add_argument("--run-id", required=True)
    pick = pi.add_mutually_exclusive_group()
    pick.add_argument("--suite", action="store_true", help="S1-S4 in one session (default: S1 alone)")
    pick.add_argument("--scenarios", nargs="+", choices=fixtures.ALL_SCENARIO_IDS,
                      help="these scenarios in one session; S5 and later run only when named here")
    pi.add_argument("--harness", choices=RELAY_HARNESSES, default="pi")
    pi.add_argument("--model", choices=tuple(MODELS), default="qwen4")
    pi.add_argument("--reasoning", help="thinking level for every request, one of the model's own "
                    + "; ".join(f"{m}: {', '.join(own.levels)}" for m, own in MODELS.items()))
    pi.add_argument("--vm", default="", help="host: running ephemeral run VM, e.g. local:ib-01")
    pi.add_argument("--budget-tokens", type=_int_in(1, MAX_BUDGET_TOKENS), default=BUDGET_TOKENS,
                    help="per task, on gateway and host (default: %(default)s)")
    pi.add_argument("--max-calls", type=_int_in(1, 1000), default=MAX_CALLS,
                    help="per task, enforced by the host, which ends the session (default: %(default)s)")
    pi.add_argument("--timeout-s", type=_int_in(1, MAX_TIMEOUT_S), default=TIMEOUT_S,
                    help="per task (default: %(default)s)")
    pi.add_argument("--memory-mib", type=_int_in(MIN_MEMORY_MIB, MAX_MEMORY_MIB), default=DEFAULT_MEMORY_MIB,
                    help="limit of the client's container (default: %(default)s)")
    pi.add_argument("--guest", action="store_true", help=argparse.SUPPRESS)
    for name in ("m22", "m23"):
        sp = sub.add_parser(name)
        sp.add_argument("--runsc", default="/usr/local/bin/runsc")
        if name == "m23":
            sp.add_argument("--image", default="agent-sandbox/base:dev")
            sp.add_argument("--repeats", type=int, default=5)
            sp.add_argument("--no-decode", action="store_true")
    args = p.parse_args(argv)
    if args.cmd == "pi":
        if args.guest:
            return _pi_guest(args.run_id, tuple(args.scenarios or ()) or (("S1", "S2", "S3", "S4") if args.suite else ("S1",)),
                             args.harness, args.budget_tokens, args.timeout_s, args.model, args.memory_mib)
        try:
            print(json.dumps(run_pi(args.run_id, args.suite, args.vm, args.harness, args.budget_tokens,
                                    args.max_calls, args.timeout_s, args.scenarios, args.model, args.reasoning,
                                    args.memory_mib), indent=2))
        except SessionAborted as exc:
            print(json.dumps(exc.ledger, indent=2))
            raise SystemExit(f"session aborted, usage not settled: {exc}") from None
        return
    out = run_m22(args.runsc) if args.cmd == "m22" else run_m23(args.runsc, args.image, args.repeats, decode_frames=not args.no_decode)
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
