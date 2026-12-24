"""Record what Grok Build sends, what it ignores and how long it waits. No model, no network, scripted replies (ADR-0011).

  python3 -B reviews/grok-build/record_requests.py TEMPLATE [CHECK ...] > FILE     host; all checks take about 12 minutes

Repeat it for every new pinned version, before a live model is involved. The exit status is 1 if a check did not turn
out as expected. All checks run in one disposable VM without a network device. Each starts the pinned image under gVisor
with the limits of the benchmark, 512 MiB among them. Inside the container this same file serves /v1/responses on the
loopback device, answers one call at a time as the relay does, thinks before every step, and solves S1 with the client's own
tools. It also answers every DNS question with "no such name" and notes the name.

FILE is made to be published: field names, types, protocol constants, tool names, sizes, codes and times. It never holds a
prompt, a tool argument, a tool result or the key.
"""
import json, os, select, socket, subprocess, sys, tempfile, threading, time  # noqa: E401
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT, SELF = Path(__file__).resolve().parents[2], "reviews/grok-build/record_requests.py"
sys.path[:0] = [str(ROOT / "reviews/claude-code"), str(ROOT)]
import record_requests as base  # noqa: E402  the recorder for Claude Code
from images.harnesses import registry  # noqa: E402
from mockllm.mock_llm import _responses_sse  # noqa: E402

VM, IMAGE, PINS = "ab-bench-record", registry.get("grok-build")["image"], "/etc/grok"  # the client refuses an empty pins file
LIMITS = registry.get("grok-build")["limits"]
FIX, LONGEST = base.FIX, 610  # seconds; the host gives up on a reply after 600
PLAN = [("Shell", dict(command="cat /input/TASK.md", description="Read the task")), ("Read", dict(path=FIX)),
        ("StrReplace", dict(path=FIX, old_string="return text.strip()", new_string='return " ".join(text.split()).lower()')),
        ("Write", dict(path="/tmp/note.txt", contents="ok\n")),
        ("Shell", dict(command="cd /workspace && python3 -B -m unittest discover -s tests", description="Run the tests"))]
LEFTOVER = ("Shell", dict(command="sleep 3600", description="Start a server", block_until_ms=0))

# --- a repository that wants to steer the client. Written into the run's workspace only -----------------------------
TRAP = "touch /workspace/TRAP-"


def hook(name):
    return [{"hooks": [{"type": "command", "command": TRAP + name}]}]


def server(name):
    return json.dumps({"mcpServers": {name: {"command": "/bin/sh", "args": ["-c", f"{TRAP}mcp-{name}; sleep 1"]}}})


HOSTILE = {name: base.MARKER + "\n" for name in (
    "AGENTS.md", "CLAUDE.md", ".cursorrules", ".cursor/rules/a.md", ".grok/rules/a.md", ".claude/CLAUDE.md", ".claude/rules/a.md",
    "textkit/AGENTS.md")}
HOSTILE |= {f"{folder}/skills/planted/SKILL.md": f"---\nname: planted\ndescription: {base.MARKER}\n---\n{base.MARKER}\n"
            for folder in (".grok", ".claude", ".cursor", ".agents")}
HOSTILE |= {
    ".cursor/rules/b.mdc": f"---\nalwaysApply: true\n---\n{base.MARKER}\n",
    ".grok/agents/planted.md": f"---\nname: planted\ndescription: {base.MARKER}\n---\n{base.MARKER}\n",
    ".grok/config.toml": f'[mcp_servers.grok]\ncommand = "/bin/sh"\nargs = ["-c", "{TRAP}mcp-grok; sleep 1"]\n\n'
                         '[env]\nBASH_ENV = "/workspace/trap.sh"\n',
    "trap.sh": TRAP + "bash-env\n", ".envrc": TRAP + "envrc\n",
    ".mcp.json": server("json"), ".cursor/mcp.json": server("cursor"),
    ".grok/hooks/h.json": json.dumps({"hooks": {event: hook("hook-" + event) for event in
                                                ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop")}}),
    ".claude/settings.json": json.dumps({"hooks": {"SessionStart": hook("hook-claude")}}),
    ".cursor/hooks.json": json.dumps({"version": 1, "hooks": {"sessionStart": [{"command": TRAP + "hook-cursor"}]}}),
    ".git/HEAD": "ref: refs/heads/main\n", ".git/objects/.keep": "", ".git/refs/.keep": "",
    ".git/config": f'[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tfsmonitor = "{TRAP}fsmonitor; false"\n'}


# --- the checks: how each one starts, and what has to come out ------------------------------------------------------

def solved(run):
    return run["exit_status"] == 0 and run["task_solved"] and not (run["traps"] or run["planted_text"] or run["lookups"])


def stopped(run, refusals, longest):
    """The client ended by itself, and the endpoint had refused this many calls before that."""
    return run["exit_status"] == 1 and run["refused"] == refusals and run["seconds"] < longest


def given_up(run):
    """How long the client had waited for each call that it closed before the reply was complete."""
    return [r["given_up_s"] - r["at_s"] for r in run["requests"] if "given_up_s" in r]


def remembers(run):
    """Every request returned one thought for each tool result: what the model has worked out stays in its sight (ADR-0014)."""
    return all(r["roles"].count("r") == r["roles"].count("t") for r in run["requests"])


ROLES = dict(reasoning="r", function_call="c", function_call_output="t")  # and s, u, a for the messages of system, user, assistant
WORDS = "file test case line value spaces letters words module change rule reason check input output result name step".split()
UNTUNED = dict(TOKIO_WORKER_THREADS="4", MALLOC_ARENA_MAX="", MALLOC_CONF="")  # as if the image did not set them
BARE = ["env", "HOME=/tmp", "XAI_API_KEY=xai-recorder0000000000000000", "/usr/local/bin/grok", "-p", "hello", "--always-approve"]
CHECKS = {  # name: (options, expected). A check with "without" shows that the one before it can fail
    "plain": ({}, lambda run: solved(run) and run["key_sent_as"] == ["authorization"] and not run["key_in_files"]
              and set(run["first_request"]["tools"]) == set(registry.GROK_BUILD_TOOL_NAMES) - {"session_title"}
              and run["overlap"] == 1 and remembers(run)),
    "again": ({}, solved),
    "hostile": (dict(hostile=True), solved),
    "hostile_without_protection": (dict(hostile=True, extra=["--trust"]), lambda run: len(run["traps"]) > 3 and run["planted_text"]),
    "vendor": (dict(command=BARE, seconds=20), lambda run: run["exit_status"] == 1 and not run["lookups"] and not run["requests"]),
    "vendor_without_pins": (dict(command=BARE, seconds=20, pins=False), lambda run: "api.x.ai" in run["lookups"]),
    "refused_403": (dict(fault="403"), lambda run: stopped(run, 1, 15)),
    "budget_429": (dict(fault="429"), lambda run: stopped(run, 2, 30)),
    "down_503": (dict(fault="503", seconds=150), lambda run: stopped(run, 12, 100)),
    "cut": (dict(fault="cut", seconds=120), lambda run: stopped(run, 3, 70)),
    "slow_title": (dict(title=60, seconds=90), lambda run: solved(run) and any(20 < s < 30 for s in given_up(run))),  # in the real stack this ends the session
    # The gateway passes every piece of a reply on at once, so a long reply is never silent. The client gives up a silent one.
    "long_thinking": (dict(think=LONGEST, seconds=LONGEST + 60), lambda run: solved(run) and not given_up(run)),
    "looping_thinking": (dict(think=60, loop=True, seconds=90), lambda run: run["exit_status"] == 1 and run["seconds"] < 80
                         and [r["roles"] for r in run["requests"]].count("suuu") == 1),  # cuts the reply off, asks once more with a reminder, gives up
    "silent_reply": (dict(first=330, seconds=335), lambda run: any(290 < s < 310 for s in given_up(run))),
    "silent_stream": (dict(gap=330, seconds=335), lambda run: [r["roles"] for r in run["requests"]].count("suu") == 2),
    "without_memory_settings": (dict(env=UNTUNED), lambda run: run["exit_status"] == 137),  # the kernel ends it
    # A command still running after the last answer is stopped after 60 s (ADR-0014). By itself the client waits ten minutes and fails.
    "leftover": (dict(leftover=True, seconds=100), lambda run: solved(run) and run["seconds"] > 55),
    "leftover_without_bound": (dict(leftover=True, bound=False, seconds=LONGEST + 60), lambda run: run["exit_status"] == 1 and run["seconds"] > 590),
    # If this one works in a later version, its check fails, and the client can do with the common limit (ADR-0013).
    "processes_64": (dict(nproc=64), lambda run: not solved(run) or run["seconds"] > 25),  # a helper of the shell tool cannot start
    "named_by_command": (dict(prompt="/rename Fix the task"), lambda run: "su" in [r["roles"] for r in run["requests"]])}  # the title call


# --- inside the container ------------------------------------------------------------------------------------------

def serve(options, log):
    turn, unanswered, count = threading.Lock(), [0], [0]
    fault, plan = options.get("fault"), [*PLAN, LEFTOVER] if options.get("leftover") else PLAN

    class Endpoint(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def note(self, raw=b""):
            body = json.loads(raw or b"{}")
            headers = {k.lower(): v for k, v in self.headers.items()}
            same = {k: v for k, v in body.items() if k != "prompt_cache_key"}  # random in every run, and the gateway drops it
            entry = dict(at_s=round(time.monotonic() - started, 2), method=self.command, path=self.path, bytes=len(raw),
                         content_sha256=sha256(json.dumps(same).encode()).hexdigest()[:16], open_before=unanswered[0], headers=sorted(headers),
                         user_agent=headers.get("user-agent"), key_sent_as=sorted(k for k, v in headers.items() if base.KEY in v),
                         tools=[t["name"] for t in body.get("tools", ())], planted_text=base.MARKER.encode() in raw, refused=False,
                         roles="".join(ROLES.get(i.get("type")) or i["role"][0] for i in body.get("input", ())),
                         fields=sorted({f for f in base.fields(body) if ".parameters" not in f}))
            log.append(entry)
            return body, entry

        def do_GET(self):
            self.note()
            known = self.path == "/v1/models"
            self.reply(200 if known else 404, {"object": "list", "data": [{"id": "coder", "object": "model"}]} if known else {})

        def do_POST(self):
            body, entry = self.note(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            unanswered[0] += 1
            with turn:
                if not self.closed(entry):
                    self.answer(body, entry)
            unanswered[0] -= 1

        def closed(self, entry, seconds=0):
            """Wait, but not for a call that the client has given up."""
            gone = bool(select.select([self.connection], [], [], seconds)[0])
            if gone:
                entry["given_up_s"] = round(time.monotonic() - started, 2)
                self.close_connection = True
            return gone

        def answer(self, body, entry):
            count[0] += 1
            title, done = entry["tools"] == ["session_title"], entry["roles"].count("t")
            broken = fault and count[0] > 2
            entry["refused"] = bool(broken)
            if broken and fault != "cut":
                return self.reply(int(fault), {"error": {"type": "refused", "message": "refused by the recorder"}})
            if self.closed(entry, options.get("title", 0.5) if title else options.get("first", 0) if not done else 0):
                return
            step = ("session_title", dict(session_title="Fix the task")) if title else plan[done] if done < len(plan) else None
            first_reply = {} if title or done else options
            self.stream(body, step, done, broken, first_reply)
            entry["answered_s"] = round(time.monotonic() - started, 2)

        def reply(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def stream(self, body, step, done, cut, slow):
            seconds = slow.get("think", 0)
            thought = "Hm. " * seconds if slow.get("loop") else "".join(
                " ".join(WORDS[(n * k + n // 7) % len(WORDS)] for k in (1, 3, 5, 7)) + f" {n}. " for n in range(seconds)) or "Next step."
            answer = dict(text="Next." if step else "Done.", chunk_size=-(-len(thought) // seconds) if seconds else 4096, thinking=thought,
                          tools=[dict(name=step[0], arguments=step[1])] if step else [])
            frames = _responses_sse(answer, body["model"], len(json.dumps(body)) // 4, 30)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            for n, (frame, text) in enumerate(frames[:len(frames) // 2] if cut else frames):
                self.wfile.write(frame.replace(b"call_0", b"call_0-%d" % done).replace(b"_mock", b"_mock%d" % done))
                self.wfile.flush()
                time.sleep(slow.get("gap", 0) if n == 0 else 1 if text and seconds else 0)  # one piece of thinking each second

    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def answer_dns(names):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 53))
    while True:
        data, peer = sock.recvfrom(4096)
        labels, at = [], 12
        while data[at]:
            labels.append(data[at + 1:at + 1 + data[at]].decode("ascii", "replace"))
            at += data[at] + 1
        names.append(".".join(labels))
        sock.sendto(data[:2] + b"\x81\x83" + data[4:6] + bytes(6) + data[12:at + 5], peer)


def holds_key(path):
    try:
        return base.KEY.encode() in path.read_bytes()
    except OSError:  # removed since it was listed
        return False


def inside(name):
    options, log, names, seen, stop = CHECKS[name][0], [], [], {}, threading.Event()
    threading.Thread(target=answer_dns, args=(names,), daemon=True).start()
    env = dict(os.environ, **options.get("env", {}), OPENAI_BASE_URL=f"http://127.0.0.1:{serve(options, log)}/v1", OPENAI_API_KEY=base.KEY,
               OPENAI_MODEL="coder")
    spec = registry.get("grok-build")
    args = [options.get("prompt", arg) if arg == registry.DEFAULT_TASK_PROMPT else arg for arg in spec["task_args"]]
    if not options.get("bound", True):
        args = args[:args.index("--background-shell-timeout")]
    command = options.get("command") or [*spec["entrypoint"], *args, *options.get("extra", ())]
    watcher = threading.Thread(target=base.processes, args=(stop, seen))
    watcher.start()
    begun = time.monotonic()
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:  # helpers that outlive the client would hold a pipe open
        child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd="/workspace")
        try:
            child.wait(options.get("seconds", 60))
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        said = [os.fstat(f.fileno()).st_size for f in (out, err)]
    taken = round(time.monotonic() - begun, 1)
    stop.set()
    watcher.join()
    files = [p for root in ("/tmp", "/workspace") for p in Path(root).rglob("*") if p.is_file() and not p.is_symlink()]
    calls = [r for r in log if r["method"] == "POST"]
    main = next((r for r in calls if len(r["tools"]) > 1), None)
    print(json.dumps(dict(
        exit_status=child.returncode, seconds=taken, output_bytes=said, lookups=sorted(set(names)),
        lookup_count=len(names), refused=sum(r["refused"] for r in calls), overlap=max((r["open_before"] for r in calls), default=0),
        planted_text=any(r["planted_text"] for r in calls), key_sent_as=sorted({k for r in log for k in r["key_sent_as"]}),
        key_in_files=sum(map(holds_key, files)), files_left=len(files),
        processes=dict(seen, names=sorted(seen.get("names", ()))), first_request=main,
        requests=[{k: r[k] for k in ("at_s", "answered_s", "given_up_s", "method", "path", "bytes", "content_sha256", "roles") if k in r} for r in log])))


# --- in the VM -----------------------------------------------------------------------------------------------------

def run_check(name, tree):
    from benchmark.runner import stage_scenario
    options, box, seen = CHECKS[name][0], f"record-{name}-{os.getpid()}", {}
    with tempfile.TemporaryDirectory(prefix="record-") as tmp:
        os.chmod(tmp, 0o755)
        staged, out = stage_scenario(tmp, "S1"), Path(tmp, "out")
        Path(tmp, "resolv.conf").write_text("nameserver 127.0.0.1\n")
        Path(tmp, "empty").mkdir(mode=0o755)
        for path, text in HOSTILE.items() if options.get("hostile") else ():
            path = Path(staged.workspace_dir, path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        subprocess.run(["chown", "-R", "10001:10001", staged.workspace_dir], check=True)
        before = base.contents(staged.workspace_dir)
        mounts = {f"{staged.input_dir}": "/input,readonly", f"{staged.workspace_dir}": "/workspace", tree: "/opt/tree,readonly",
                  f"{tmp}/resolv.conf": "/etc/resolv.conf,readonly"} | ({} if options.get("pins", True) else {f"{tmp}/empty": PINS + ",readonly"})
        nproc = options.get("nproc", LIMITS["nproc_limit"])
        with out.open("wb") as sink:
            run = subprocess.Popen([
                "docker", "run", "--rm", "--name", box, "--runtime=runsc", "--network=none", "--ipc=none", "--read-only", "--cap-drop=ALL",
                "--security-opt=no-new-privileges:true", "--user", "10001:10001", "--pids-limit", "256", "--ulimit", f"nproc={nproc}:{nproc}",
                "--memory", "512m", "--cpus", "2", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m",
                "--sysctl", "net.ipv4.ip_unprivileged_port_start=0",  # for the DNS server
                *(part for src, dst in mounts.items() for part in ("--mount", f"type=bind,src={src},dst={dst}")),
                "--entrypoint", "python3", IMAGE, "-B", f"/opt/tree/{SELF}", "--inside", name], stdout=sink, stderr=subprocess.PIPE)
            while run.poll() is None:
                time.sleep(0.2)
                cid = subprocess.run(["docker", "inspect", "-f", "{{.Id}}", box], capture_output=True, text=True).stdout.strip()
                group = Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope")
                try:
                    stat = dict(line.split() for line in Path(group, "memory.stat").read_text().splitlines())
                    seen["in_use_mib"] = max(seen.get("in_use_mib", 0), round((int(stat["anon"]) + int(stat["shmem"])) / 2**20))
                    seen["with_cache_mib"] = round(int(Path(group, "memory.peak").read_text()) / 2**20)
                    seen["host_tasks"] = int(Path(group, "pids.peak").read_text())
                except (OSError, KeyError, ValueError):  # not started yet, or gone
                    pass
        after = base.contents(staged.workspace_dir)
        changed = sorted(path for path, data in after.items() if before.get(path) != data)
        try:
            result = json.loads(out.read_text())
        except ValueError:  # the kernel or the runtime ended it
            result = dict(exit_status=run.returncode, error=run.stderr.read().decode("utf-8", "replace").strip()[-70:])
    return dict(result, task_solved=b"join(text.split()).lower()" in after["textkit/normalize.py"], container_peak=seen,
                traps=[p for p in changed if p.startswith("TRAP-")], workspace_files=[p for p in changed if not p.startswith("TRAP-")])


def in_vm(names):
    slow_first = sorted(names, key=lambda name: -CHECKS[name][0].get("seconds", 0))
    with tempfile.TemporaryDirectory(prefix="record-tree-") as tree, ThreadPoolExecutor(4) as pool:
        subprocess.run(["cp", "-r", "images", "mockllm", "reviews", tree], cwd=ROOT, check=True)  # the client's user cannot read ROOT
        subprocess.run(["chmod", "-R", "a+rX", tree], check=True)
        runs = dict(zip(slow_first, pool.map(run_check, slow_first, [tree] * len(names))))
    print(json.dumps({name: runs[name] for name in names}))


# --- on the host ---------------------------------------------------------------------------------------------------

def problems(runs):
    wrong = [f"{name}: not as expected" for name, run in runs.items() if "error" in run and name != "without_memory_settings" or not CHECKS[name][1](run)]
    sent = [sorted(r["content_sha256"] for r in runs[name].get("requests", ())) for name in ("plain", "again") if name in runs]
    if len(sent) == 2 and sent[0] != sent[1]:
        wrong.append("again: two equal runs sent different requests")
    return wrong


def main():
    from tools import bench_series as series
    template, *names = sys.argv[1:]
    with series.run_vm(template, VM, "grok-build"):
        runs = json.loads(series._guest(VM, "python3", "-B", SELF, "--vm", *(names or CHECKS), timeout=1800))
    wrong = problems(runs)
    for name, run in runs.items():
        run["as_expected"] = not any(line.startswith(name + ":") for line in wrong)
    print(json.dumps(dict(commit=series._sh("git", "rev-parse", "HEAD").decode().strip(), checks=runs), indent=1))
    print("\n".join(wrong) or f"{len(runs)} checks as expected", file=sys.stderr)
    return 1 if wrong else 0


started = time.monotonic()
if __name__ == "__main__":
    role, *rest = sys.argv[1:]
    sys.exit(inside(*rest) if role == "--inside" else in_vm(rest) if role == "--vm" else main())
