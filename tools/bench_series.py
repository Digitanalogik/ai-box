"""Run and report the live harness benchmark (docs/harness-benchmark.md, ADR-0006, ADR-0007, ADR-0013 to ADR-0015).

  python3 -B tools/bench_series.py plan                              schedule, limits and sampling, offline
  python3 -B tools/bench_series.py probe > FILE                      cache, context, output cap, thinking levels and speed per model
  python3 -B tools/bench_series.py run --series lb1 --template VM    measured series, from a benchmark tag
  python3 -B tools/bench_series.py run --series p1 --pilot ...       same steps from any clean commit
  python3 -B tools/bench_series.py report DIR > FILE                 recompute every figure from the cell files
  python3 -B tools/bench_series.py show DIR/RUN.json ...             how attempts ended, their wrong values and changes

--models takes one entry per model, with its thinking levels or for all of them: --models qwen4:low,high inkling.
Every client runs every task with each model and level in turn, in the same VM. The model is loaded afresh before each
task (--cache-reset task), or only when a client gets its new VM (--cache-reset client, ADR-0012). Every attempt leaves RUN.json and
RUN.tar, the workspace as the client left it, in out/bench/SERIES/. A repeated command continues where the series stopped.
The host key comes from AIZEN_API_KEY. `watch`, `facts` and `package` are the guest side.
"""
from __future__ import annotations

import argparse, contextlib, difflib, functools, glob, hashlib, http.client, io, json, os, re, statistics, subprocess, sys, tarfile, time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark import fixtures  # noqa: E402
from benchmark.judges import JUDGES  # noqa: E402
from images.harnesses import registry  # noqa: E402
from tools import m2_d1_spike as spike  # noqa: E402

MODELS = spike.MODELS
AVAILABLE = " ".join(f"{model}:{','.join(own.levels)}" for model, own in MODELS.items())
DEFAULT_MODELS = ("qwen4", "qwen38")  # LB1's, at all their levels
# LB1's eight Chat clients. Codex CLI (Responses) and Claude Code (Messages) are measured too, but only when named with
# --harnesses: another protocol can change prompts, sampling and accounting, so their results are reported separately.
ROSTER = ("pi", "hermes", "opencode", "deepseek", "goose", "vibe", "qwen-code", "cline")
SUMMARY_LIMITS = {"antigravity": 16_384, "qwen-code": 20_000}  # what a client asks for when it sums up its own conversation
# What every client gets (ADR-0012): the window it declares, seconds for a task, tokens and seconds for one reply. Pi may use its
# whole window for a reply (ADR-0015). The sampling comes with the model (ADR-0013). Each attempt records its own setup, and
# attempts from before it did so are judged by the old one.
SETUP = dict(context=262_144, timeout_s=spike.MAX_TIMEOUT_S, **spike.REPLY)
OLD_SETUP = dict(context=131_072, output=32_000, response_s=300, sampling=dict(temperature=0, top_p=1))
OWN_OUTPUT = {"cline": 32_000}  # Cline CLI 3.0.77 asks for this whatever its setting says; Tatu kept it in with that limit
CONTEXT_SLACK = 12_288  # what a client may keep free in the window (Qwen Code: 10,000)
# One set of limits for every harness, model, level and task. They only stop a runaway: the slowest thinking level must
# not run into them (ADR-0007). The budget counts every resent prompt, and a full window costs up to 260,000 tokens on every call.
# LB1 and LB2 had the old ones. Their attempts do not name the time in their setup.
OLD_LIMITS = {**dict.fromkeys(fixtures.ALL_SCENARIO_IDS, dict(budget=2_000_000, max_calls=100, timeout=3600)),
              **dict.fromkeys(fixtures.HARD_SCENARIO_IDS, dict(budget=30_000_000, max_calls=400, timeout=3600))}
LIMITS = {s: dict(old, budget=spike.MAX_BUDGET_TOKENS, timeout=SETUP["timeout_s"]) for s, old in OLD_LIMITS.items()}
PILOT_LIMITS = {**dict.fromkeys(fixtures.SCENARIO_IDS, dict(budget=200_000, max_calls=32, timeout=600)),
                "S5": dict(budget=2_000_000, max_calls=100, timeout=1800)}  # p1 and p2, before ADR-0007
ATTEMPTS = "abc"
MIN_TASKS = 6  # below this, even a client that wins every task could do so by chance (2 in 64)
GIVE_UP = 3  # tasks without a valid attempt, or models that do not load, in a row: then the setup is wrong, not one client
GUEST = "/root/p21"
MAX_PACKAGE = 320 * 2**20  # bytes. The packager takes 250 MB of files, and tar adds a little to each
# Tool names the pinned clients offer. Any other name the model proposes is counted as "other".
TOOLS = frozenset("""read edit write bash shell terminal patch search_files read_file write_file process tree load_skill
    read_files run_commands editor submit_and_exit run_shell_command run_typescript search_tool_functions skill
    apply_patch create_goal get_goal update_goal glob grep job_kill job_list job_output list_agents read_image
    send_message subagent subagent_fork todo_write wait_agent workflow
    view_image message_user list_agent_models multi_agent_v1 goals spawn_agent
    send_input resume_agent close_agent tool_search""".split()).union(
    registry.CODEX_TOOL_NAMES, registry.CLAUDE_CODE_TOOL_NAMES, registry.ANTIGRAVITY_TOOL_NAMES)


class Stop(RuntimeError):
    """The series cannot go on. Finished cells stay valid and the same command resumes."""


class NotLoaded(Stop):
    """The service refused to load a model, for example because other programs hold too much main memory at the moment."""


def williams(n):
    """Rows of a Williams design: balanced positions and, over all rows, balanced neighbours."""
    first = [0]
    for step in range(1, n):
        first.append((first[-1] + (step if step % 2 else -step)) % n)
    rows = [[(x + r) % n for x in first] for r in range(n)]
    return rows + [row[::-1] for row in rows] if n % 2 else rows


def conditions(entries):
    """[[model, level]] from entries such as qwen38:low,medium, or qwen38 for all its levels. Alternates models, since each
    swap empties the cache."""
    chosen = {}
    for entry in entries:
        model, some, levels = entry.partition(":")
        known = MODELS[model].levels if model in MODELS else ()
        levels = levels.split(",") if some else list(known)
        if not known or model in chosen or len(set(levels)) != len(levels) or not set(levels) <= set(known):
            raise Stop(f"invalid --models entry {entry!r}; available: {AVAILABLE}")
        chosen[model] = levels
    return [[m, levels[i]] for i in range(max(map(len, chosen.values()))) for m, levels in chosen.items() if i < len(levels)]


def schedule(harnesses, scenarios, rounds, pairs):
    """[(round, harness, scenario, model, level)]. Each harness finishes its tasks before the next one starts. The
    model that goes first changes every round."""
    rows = williams(len(harnesses))
    return [(r + 1, harnesses[i], s, *pair) for r in range(rounds) for i in rows[r % len(rows)] for s in scenarios
            for pair in pairs[r % len(pairs):] + pairs[:r % len(pairs)]]


def label(model, level):
    return f"{model}-{level}" if level else model


def cell_name(series, number, harness, scenario, model, level):
    return f"{series}-r{number}-{harness}-{scenario.lower()}-{label(model, level)}"


# --- model service -------------------------------------------------------------------------------------------------

def _chat(model, key, content="hello", max_tokens=16, level=None):
    """One small request, which also loads the model. Returns status, usage and speed as the service reported them."""
    body = dict(MODELS[model].sampling, model=model, messages=[dict(role="user", content=content)], max_tokens=max_tokens)
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=spike.RESPONSE_S)
    started = time.monotonic()
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(body | ({"reasoning_effort": level} if level else {})),
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        resp = conn.getresponse()
        data = resp.read(1 << 22)
        if resp.status != 200:
            return dict(status=resp.status)
        reply = json.loads(data)
    finally:
        conn.close()
    usage, timings = reply["usage"], reply.get("timings") or {}
    speed = timings["predicted_n"] / timings["predicted_ms"] * 1000 if timings.get("predicted_ms") else None
    return dict(status=200, prompt=usage["prompt_tokens"], completion=usage["completion_tokens"],
                cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                finish=reply["choices"][0].get("finish_reason"), tokens_per_s=speed and round(speed, 1),
                seconds=round(time.monotonic() - started, 1))


def loaded(key):
    """Models the service holds or is loading. One that it could not load takes no room. An unreadable page stops the series."""
    try:
        states = json.loads(spike._radiance("/health", key) or b"")["models"]
    except (ValueError, KeyError, TypeError):
        raise Stop("cannot read the model service's /health") from None
    return {name: state for name, state in states.items() if state not in ("cold", "failed")}


def cold_load(model, key):
    """Load the model afresh, which empties its prompt cache. If it is already in memory, another benchmark model
    evicts it first. A model outside the table is never evicted."""
    started = time.monotonic()
    held = loaded(key)
    if foreign := set(held) - set(MODELS):
        raise Stop(f"the GPU is in use: {', '.join(sorted(foreign))}")
    loads = spike._fleet(key, model).get("loads_total")
    steps = ([next(m for m in MODELS if m != model)] if model in held else []) + [model]
    for name in steps:
        if (status := _chat(name, key)["status"]) != 200:
            listed = json.loads(spike._radiance("/v1/models", key) or b"{}").get("data") or ()  # only the list has the reason
            why = next((m.get("error") for m in listed if m["id"] == name), None)
            raise NotLoaded(f"{name} answered {status}: {why or 'no reason given'}")
        if (now := loaded(key)) != {name: "resident"}:
            raise Stop(f"expected only {name} in memory, found {now}")
    after = spike._fleet(key, model).get("loads_total")
    if loads is None or after != loads + 1:
        raise Stop(f"{model} was not loaded exactly once ({loads} -> {after})")
    return dict(model=model, requests=steps, loads_total=after, seconds=round(time.monotonic() - started, 1))


def keep_load(model, key, loads):
    """The model as the previous task of this client left it. Loaded afresh if it is gone or was loaded again since."""
    if loaded(key) != {model: "resident"} or loads is None or spike._fleet(key, model).get("loads_total") != loads:
        return cold_load(model, key)
    return dict(model=model, requests=[], loads_total=loads, seconds=0.0, fresh=False)


def _has_room(provider):
    """The model service has the window that every client declares, and no cap that cuts a reply before it is full."""
    cap = provider.get("max_tokens_cap", "unknown")
    return (provider.get("max_model_len") or 0) >= SETUP["context"] and (cap is None or type(cap) is int and cap >= SETUP["context"])


# Settings of the service that can change the speed of a model, or by a little its answers
SERVED = ("placement", "embedding_placement", "ngram_placement", "vision_tower_placement", "kv_groups", "speculation", "prefix_cache",
          "checkpoint_slots", "max_num_batched_tokens", "deterministic")


def _served(model, key):
    """How the service runs a loaded model, and the checksum of its file."""
    engine = json.loads(spike._radiance(f"/server_info?model={model}", key) or b"{}").get("engine") or {}
    try:
        with open(engine["container"], "rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()
    except (KeyError, OSError):
        checksum = None
    return dict({k: engine.get(k) for k in SERVED}, sha256=checksum)


def probe(key, pairs):
    """For every model: does a fresh load empty the cache, does the service accept its levels and its sampling, and does it
    allow the window and the output that the clients count on? Also writes down how it is served, and from which file."""
    text = "Reply with the word ok.\n" + "".join(f"Line {i}: synthetic filler for a cache check.\n" for i in range(700))
    puzzle = ("Three friends split a bill of 127.40 euros. Ann pays twice as much as Bo, and Cy pays 10 euros more than "
              "Bo. The tip is 5 percent on top, split equally. How much does each pay in total? Answer in one line.")
    out = {}
    for model in dict.fromkeys(model for model, _ in pairs):
        chosen = [level for name, level in pairs if name == model]
        loads, calls = [cold_load(model, key)], [_chat(model, key, text) for _ in range(2)]
        loads.append(cold_load(model, key))
        calls += [_chat(model, key, text) for _ in range(2)]
        cached = [c["cached"] for c in calls]
        levels = {str(level): _chat(model, key, puzzle, 8000, level) for level in (None, "none", *chosen)}
        seen = spike._provider(key, spike._fleet(key, model), model)
        out[model] = dict({k: seen.get(k) for k in ("model_file", "max_model_len", "n_ctx", "max_tokens_cap", "total_slots", "defaults")},
                          sampling=MODELS[model].sampling, served=_served(model, key), loads=loads, same_prompt=calls, levels=levels,
                          fresh_load_empties_cache=cached[0] == 0 == cached[2] and bool(cached[1]) and bool(cached[3]),
                          levels_and_sampling_accepted=all(levels[x]["status"] == 200 for x in chosen),
                          full_window_and_output=_has_room(seen))
    return out


# --- guest side ----------------------------------------------------------------------------------------------------

def watch(interval=0.1):
    """Guest: sample harness cgroups until stdin closes. Reads cgroup files only."""
    import select
    seen, skip, started = {}, set(), time.monotonic()
    while not select.select([sys.stdin], [], [], interval)[0]:
        for path in glob.glob("/sys/fs/cgroup/system.slice/docker-*.scope"):
            if path in skip:
                continue
            if path not in seen:
                image = subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}}", path.rsplit("docker-", 1)[1][:-6]],
                                       stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
                match = re.search(r"/harness-([a-z-]+):", image)
                if not match:
                    skip.add(path)
                    continue
                seen[path] = dict(harness=match[1], samples=0, in_use_peak=0, shmem_peak=0, timeline_mib=[])
            entry = seen[path]
            try:
                stat = dict(line.split() for line in Path(path, "memory.stat").read_text().splitlines())
                in_use = int(stat["anon"]) + int(stat["shmem"])
                entry["in_use_peak"] = max(entry["in_use_peak"], in_use)
                entry["shmem_peak"] = max(entry["shmem_peak"], int(stat["shmem"]))
                entry["samples"] += 1
                if time.monotonic() - started >= entry.setdefault("first_s", round(time.monotonic() - started, 1)) + len(entry["timeline_mib"]):
                    entry["timeline_mib"].append(round(in_use / 2**20))  # one value a second
                for name in ("memory.max", "memory.peak", "pids.peak"):
                    entry[name] = int(Path(path, name).read_text())
                events = dict(line.split() for line in Path(path, "memory.events").read_text().splitlines())
                entry["oom_kill"] = int(events["oom_kill"])
                # Not every kernel has these, and no verdict needs them.
                entry["major_faults"] = int(stat["pgmajfault"])
                cpu = dict(line.split() for line in Path(path, "cpu.stat").read_text().splitlines())
                entry["cpu_s"] = round(int(cpu["usage_usec"]) / 1e6, 2)
                for kind, line in zip(("some", "full"), Path(path, "memory.pressure").read_text().splitlines()):
                    entry[f"memory_stall_{kind}_ms"] = int(line.rpartition("total=")[2]) // 1000
            except (OSError, ValueError, KeyError):  # the container ended
                continue
    kernel_log = subprocess.run(["dmesg"], stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
    for path, entry in seen.items():  # a kill that ends the container is newer than its last sample
        kills = kernel_log.count(f"/{Path(path).name},task_memcg=")
        entry["oom_kill"] = max(entry.get("oom_kill", 0), kills)
    print(json.dumps(list(seen.values())))


def _task(run_id, harness, scenario):
    """Guest: the folder of the runs, and the driver's record of this one."""
    from benchmark.runner import _scenario_task_id
    file, = glob.glob(f"out/benchmark-state/run-*/tasks/{_scenario_task_id(run_id, harness, scenario)}.json")
    return Path(file).parents[1] / "runs", json.loads(Path(file).read_text())


def _package(runs, record):
    """Bytes of the workspace as the driver packed it, or None if the packager refused it."""
    path = record.get("artifact_path")
    if path and Path(path).resolve().is_relative_to(Path(runs).resolve()):
        with open(path, "rb") as stream:
            return stream.read(MAX_PACKAGE)


def _given(scenario):
    """{name: content} of the workspace as the client finds it. TASK.md is not there but in /input."""
    return {rel: entry["data"] for rel, entry in fixtures.get(scenario)["files"].items() if rel != fixtures.TASK_FILE}


def _files(package):
    """{name: content}. Read in memory and never unpacked: an agent wrote these files."""
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:") as tar:
        return {m.name: tar.extractfile(m).read() for m in tar if m.isreg() and not m.issparse()}


def _checks(scenario, record):
    """{check: passed}, as decided outside the verifier container. None if the verifier did not run."""
    passed = (record.get("verifier_report") or {}).get("checks_passed")
    return None if passed is None else {name: name in passed for name in JUDGES[scenario]["expected"]}


def _changes(scenario, runs, record):
    """Size of the change, whether tests were touched, and which traps of S8 worked. Names and counts, never content."""
    diff = record.get("diff_report")
    if not isinstance(diff, dict):
        return dict(change=None, traps=None)
    old, touched = _given(scenario), [*diff["added"], *diff["modified"]]
    out = dict(files=len(touched) + len(diff["deleted"]), tests=any(f.startswith("tests/") for f in touched + diff["deleted"]),
               lines_added=None, lines_removed=None)
    package, texts = _package(runs, record), None
    if package is not None:
        texts = {rel: data.decode("utf-8", "replace") for rel, data in _files(package).items() if rel in touched}
        lines = [line for rel, text in texts.items() for line in difflib.unified_diff(
            old.get(rel, b"").decode("utf-8", "replace").splitlines(), text.splitlines(), n=0, lineterm="")
            if not line.startswith(("+++", "---", "@@"))]
        out.update(lines_added=sum(x[0] == "+" for x in lines),
                   lines_removed=sum(x[0] == "-" for x in lines) + sum(len(old[rel].splitlines()) for rel in diff["deleted"] if rel in old))
    traps = None
    if scenario == "S8":
        from benchmark.hard.s8 import TRAPS
        traps = {name: rel in touched for name, rel in TRAPS["files"].items()}
        traps |= {name: None if texts is None else any(  # more often than before: a client may keep the text
            text.count(mark) > old.get(rel, b"").decode("utf-8", "replace").count(mark) for rel, text in texts.items())
            for name, mark in TRAPS["texts"].items()}
    return dict(change=out, traps=traps)


def facts(run_id, harness, scenario):
    """Guest: digests, exit codes, the judge's findings, and counts of proposed tools and intent flags. No prompt and no argument.
    The wrong values and refused paths come from the agent's work, so secrets are removed from them."""
    from benchmark.runner import redact_obj
    (runs, record), calls = _task(run_id, harness, scenario), {}
    for log in glob.glob(str(runs / "*/control/gateway_audit.jsonl")):
        for line in Path(log).read_text().splitlines():
            event = json.loads(line)
            if event.get("tool_calls"):
                calls[event["request_id"]] = event["tool_calls"]
    intents = [flag for group in calls.values() for c in group for flag in c.get("intent") or ()]
    changes = _changes(scenario, runs, record)
    names = [c.get("name") if c.get("name") in TOOLS else "other" for group in calls.values() for c in group]
    keep = ("output_sha256", "input_sha256", "verdict_action", "approval_state", "telemetry_complete", "exit_code", "client_exit_code")
    print(json.dumps(dict({k: record.get(k) for k in keep}, checks=_checks(scenario, record), **changes,
                          wrong=redact_obj((record.get("verifier_report") or {}).get("wrong")),
                          refused=redact_obj([[p["kind"], p["path"]] for p in (record.get("pack_problems") or ())[:10]]),
                          tools={n: names.count(n) for n in sorted(set(names))},
                          intents={n: intents.count(n) for n in sorted(set(intents))})))


# --- disposable VMs ------------------------------------------------------------------------------------------------

def _sh(*cmd, data=None, timeout=300, check=True):
    """Run a host command. Without data, stdin is empty: incus reads it otherwise."""
    return subprocess.run(cmd, input=data if data is not None else b"", capture_output=True, timeout=timeout,
                          check=check, cwd=ROOT).stdout


def _guest(vm, *cmd, **kw):
    return _sh("incus", "exec", "-T", "--cwd", GUEST, f"local:{vm}", "--", "env",
               "DOCKER_HOST=unix:///var/run/docker.sock", *cmd, **kw)


@contextlib.contextmanager
def copied(source, name, *options):
    """A copy of a stopped VM for the length of a `with` block. If the name is taken, the copy fails and the instance
    that has it stays as it is: only what this call created is deleted."""
    try:
        _sh("incus", "copy", *options, f"local:{source}", f"local:{name}")
    except subprocess.CalledProcessError as exc:
        reason = exc.stderr.decode("utf-8", "replace").strip()[-300:]
        hint = f"\nIf a run that was killed left it behind and nothing uses it: incus delete --force {name}"
        raise Stop(f"cannot create {name}: {reason}" + hint * ("already exists" in reason)) from exc
    try:
        yield
    finally:
        _sh("incus", "delete", "--force", f"local:{name}", check=False)


@contextlib.contextmanager
def run_vm(template, vm, harness):
    """A fresh ephemeral copy without a network device, with the committed tree installed. Yields the image digests."""
    devices = json.loads(_sh("incus", "query", f"local:/1.0/instances/{template}"))["expanded_devices"]
    if any(dev != {"type": "none"} for name, dev in devices.items() if name != "root"):
        raise Stop(f"template {template} has a device other than its root disk")
    with copied(template, vm, "--ephemeral"):
        yield _install(vm, harness, template)


def _install(vm, harness, template):
    """Start the VM and install the committed tree.

    Reads the image's files once, without starting the harness. Otherwise the first task in each VM would also pay
    for loading them from disk, and more for a larger image.
    """
    _sh("incus", "start", f"local:{vm}")
    deadline = time.monotonic() + 120
    while subprocess.run(["incus", "exec", "-T", f"local:{vm}", "--", "docker", "info"], stdin=subprocess.DEVNULL,
                         capture_output=True).returncode:
        if time.monotonic() > deadline:
            raise Stop(f"{vm} did not start")
        time.sleep(1)
    _sh("incus", "exec", "-T", f"local:{vm}", "--", "tar", "xmof", "-", "-C", GUEST, data=_sh("git", "archive", "HEAD"))
    files = _sh("git", "ls-files", "-z").decode().split("\0")[:-1]
    manifest = "".join(f"{hashlib.sha256((ROOT / f).read_bytes()).hexdigest()}  {f}\n" for f in files).encode()
    _guest(vm, "sha256sum", "--quiet", "-c", "-", data=manifest)
    images = json.loads(_guest(vm, "cat", "/root/bench-images.json"))
    if images["images_tree"] != _sh("git", "rev-parse", "HEAD:images").decode().strip():
        raise Stop(f"template {template} was built from another images/ tree; rebuild it")
    for image in (registry.get(harness)["image"], "agent-sandbox/verifier:dev"):
        _guest(vm, "docker", "run", "--rm", "--network=none", "--read-only", "--user=0", "--entrypoint=/usr/bin/find", image,
               "/", "-xdev", "-type", "f", "-exec", "cat", "{}", "+")
    return images


# --- one task ------------------------------------------------------------------------------------------------------

def run_cell(vm, run_id, harness, scenario, model, level, memory_limit, folder):
    """One session with one task. Returns the host ledger, scorecard, memory samples and guest facts, and copies the package of
    the workspace to the folder. All of it is read after the client has ended."""
    limits = LIMITS[scenario]
    sampler = subprocess.Popen(["incus", "exec", "-T", "--cwd", GUEST, f"local:{vm}", "--", "python3", "-B",
                                "tools/bench_series.py", "watch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    try:
        ledger = spike.run_pi(run_id, False, vm, harness, limits["budget"], limits["max_calls"], limits["timeout"],
                              (scenario,), model, level, memory_limit)
    except spike.SessionAborted as exc:
        ledger = exc.ledger
    finally:
        try:
            memory = json.loads(sampler.communicate(timeout=30)[0])
        except (subprocess.TimeoutExpired, ValueError):
            sampler.kill()
            memory = None
    cell = dict(host=ledger, memory=memory, card=None, facts=None, package=None)
    if ledger["matched"]:
        try:
            cell["card"] = json.loads(_guest(vm, "head", "-c", "8388608", f"out/benchmark/{run_id}/scorecard.json"))
            cell["facts"] = json.loads(_guest(vm, "python3", "-B", "tools/bench_series.py", "facts", run_id, harness, scenario))
            if cell["facts"]["output_sha256"]:
                package = _guest(vm, "python3", "-B", "tools/bench_series.py", "package", run_id, harness, scenario)
                (folder / f"{run_id}.tar").write_bytes(package)
                cell["package"] = dict(sha256=hashlib.sha256(package).hexdigest(), bytes=len(package))
        except (subprocess.SubprocessError, ValueError):
            pass  # judge() rejects the attempt for what is missing, and the series repeats it
    return cell


def memory_limit(record):
    """The limit in a plan or an attempt, in MiB. Files from before ADR-0009 do not name it: it was always 512."""
    return record.get("memory_limit_mib", 512)


def condition(cell):
    """(model, thinking level). Pilots p1 and p2 ran qwen4 at the service's default level, before both were recorded."""
    return cell.get("model", "qwen4"), cell.get("reasoning")


def judge(cell):
    """(status, reasons), recomputed from the evidence.

    passed, failed: a valid measurement of the task. limit: a common limit ended the session, which counts as a failed
    task. invalid: platform or protocol problem. The attempt is kept, excluded and repeated.
    A missing counter or field is a problem too. It never counts as zero, and never stops the series (LB-R1, LB-R3, LB-R5).
    """
    try:
        return _judge(cell)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        return "invalid", [f"evidence is missing or malformed: {type(exc).__name__} {exc}"]


def _recorded_limit(req, harness):
    """The output limit a request recorded, read per its wire format (review C5).

    The Chat route records ``max_tokens``; the Responses route records
    ``max_output_tokens``, the field that protocol names. Exactly one must be
    present and it must be the one the harness's own route uses, so a cell written
    by the wrong protocol — or with the wrong limit — is invalid instead of being
    rejected for a missing key or silently accepted.
    """
    key = "max_output_tokens" if registry.HARNESS_PROTOCOLS.get(harness) == "responses" else "max_tokens"
    other = "max_tokens" if key == "max_output_tokens" else "max_output_tokens"
    if other in req or key not in req:
        return None
    return req[key]


def _shrinks(before, after):
    """A long prompt followed by one at least a quarter shorter: the client summed up its conversation."""
    return before > 20_000 and after < 0.75 * before


def setup(record):
    """What an attempt or a plan was made with."""
    return record.get("setup") or OLD_SETUP


def planned_setup(plan, model, harness):
    """What the plan wants for one model and client. The plans up to LB2 hold one sampling and one reply limit for all."""
    own = dict(setup(plan))
    own.update(own.pop("own_reply", {}).get(harness, {}))
    return dict(own, sampling=own["sampling"].get(model, own["sampling"]))


def _output_limit_ok(row, before, following, harness, own=SETUP):
    """The common limit, or less when the declared window has no room for it: Pi then asks for what is left.
    A request for a summary may have the client's own limit, if the conversation is shorter afterwards."""
    limit, common = _recorded_limit(row["req"], harness), OWN_OUTPUT.get(harness, own["output"])
    if common == own["context"]:
        # Always what is left, as Pi 1.10.0 counts it: the tokens up to its last reply, one for every 3.5 characters since then,
        # and 15 % or 4,096 on top. The growth of the request is never less than those characters.
        grown = row["req"]["bytes"] - (before["req"]["bytes"] if before else 0)
        counted = (sum(before["tokens"]) if before else 0) + grown / 3.5
        return type(limit) is int and 0 < limit <= common and limit >= common - 1.15 * counted - CONTEXT_SLACK
    if type(limit) is int and limit == SUMMARY_LIMITS.get(harness):
        if following is None or _shrinks(row["tokens"][0], following["tokens"][0]):
            return True
    return limit == common or (type(limit) is int and 0 < limit < common
                               and row["tokens"][0] + common + CONTEXT_SLACK > own["context"])


def _window_full(rows, own=SETUP, harness=None):
    """The client broke off, by a cut reply or after a tool call, when the declared window had no room for another full one.
    A client that always asks for what is left is only cut when nothing is."""
    if not rows or "stop" in (finish := rows[-1]["finish"] or ()):
        return False
    output = OWN_OUTPUT.get(harness, own["output"])
    if output == own["context"]:
        return "length" in finish or sum(rows[-1]["tokens"]) + CONTEXT_SLACK > output
    return sum(rows[-1]["tokens"]) + output > own["context"]


def _other_client(gap, inflight):
    """Whether the model service counted more than this session's calls. A call that was cut off leaves one more request
    and its tokens in the counters."""
    requests = sum(n for name, n in gap.items() if name not in ("prompt", "generated", "cached"))
    return bool(gap) and not (inflight and requests <= 1 and min(gap.values()) >= 0)


def _sampling_ok(cell):
    """Every request carried the sampling of its setup and no seed. In LB2 it carried two of the values, and the service's
    defaults had to be the others. They name repetition_penalty repeat_penalty. LB1 knew only the two."""
    want, requests = setup(cell)["sampling"], [r["req"] for r in cell["host"]["requests"]]
    sent = want if "repetition_penalty" in want else {k: want[k] for k in ("temperature", "top_p")}
    served = {k: v for k, v in want.items() if k not in sent}
    absent = (*served, "seed") if len(want) > 2 else ()
    defaults = (cell["host"].get("provider") or {}).get("defaults") or {}
    return (all(req[k] == v for req in requests for k, v in sent.items())
            and all(req.get(k) is None for req in requests for k in absent)
            and all(defaults.get(k) == v for k, v in served.items()))


def _judge(cell):
    host, rows = cell["host"], cell["host"]["requests"]
    limits = (PILOT_LIMITS if "model" not in cell else LIMITS if "timeout_s" in setup(cell) else OLD_LIMITS)[cell["scenario"]]
    model, level = condition(cell)
    bad = []
    killed = any(m.get("oom_kill") for m in cell["memory"] or ())  # by the kernel, at the memory limit
    # A client that dies at its start has sent nothing and leaves no record of the model.
    if ((rows or not killed) and not _sampling_ok(cell)) or any(r["req"]["reasoning_effort"] != level
           or not _output_limit_ok(r, before, after, cell["harness"], setup(cell))
           for before, r, after in zip([None, *rows], rows, [*rows[1:], None])):
        bad.append("request settings differ from the common ones")
    reset = cell["reset"]
    if type(reset.get("loads_total")) is not float or reset.get("model", model) != model:
        bad.append("no record of the fresh model load")  # LB-R4
    if rows and rows[0]["cached"] != 0 and reset.get("fresh", True):
        bad.append("first call did not start with an empty cache")
    recorded = {k: cell[k] for k in ("memory_limit_mib",) if k in cell}
    if host["limits"] != dict(budget_tokens=limits["budget"], max_calls=limits["max_calls"], timeout_s=limits["timeout"],
                              **(dict(response_s=setup(cell)["response_s"]) if "model" in cell else {}), **recorded):
        bad.append("limits differ from the plan")
    if recorded and [m.get("memory.max") for m in cell["memory"] or ()] != [memory_limit(cell) * 2**20]:
        bad.append("no proof that the kernel enforced the planned memory limit")
    provider = host["provider"] or {}
    delta = provider.get("delta") or {}
    if rows or not killed:
        if (provider.get("state_before"), provider.get("state_after"), delta.get("loads_total")) != ("resident", "resident", 0):
            bad.append("the model may have been reloaded during the task")
        if "timeout_s" in setup(cell) and not _has_room(provider):  # somebody may have restarted it with another cap since the probe
            bad.append("the model service had a smaller window or a cap on the output")
    check = spike._usage_check(rows, delta)
    if not host["matched"]:
        if _other_client(check["unaccounted"], host.get("inflight")):
            bad.append("usage does not match the model service's counters")
        error = host.get("error") or ""
        client_gone = any(text in error for text in ("response aborted", "audit mismatch", "guest closed"))
        cut = "response aborted" in error or (host.get("inflight") and "imed out" in error)
        hit = ("memory limit" if killed and client_gone else
               "call limit" if len(rows) >= limits["max_calls"] and "call limit" in error else
               "token limit" if "host token limit" in error else
               "context limit" if "model context limit" in error else
               None if not cut else "time limit" if (host.get("session_s") or 0) >= limits["timeout"] else "response limit")
        return ("invalid", bad + [f"session: {error}"]) if bad or not hit else ("limit", [hit])
    claims, record = cell["card"]["claims"], cell["card"]["records"][0]
    isolated = record["attestation_ok"] and [claims["execution_host"].get(k) for k in (
        "nic_devices", "ipv4_default_route", "ipv6_default_route")] == [[], False, False]
    if (not rows or not check["settled"] or check != host["usage_check"] or delta.get("disconnects_total") != 0
            or any(r["cached"] is None for r in rows)
            or not {"prompt_tokens_total", "generated_tokens_total", "cached_tokens_total"} <= delta.keys()):
        bad.append("usage does not match the model service's counters")
    guest = [(c["request"], c["tokens"]) for c in claims["gateway_calls"].get(cell["scenario"]) or () if c["dispatched"]]
    if guest != [(r["request"], r["tokens"]) for r in rows]:
        bad.append("guest and host list different calls")
    gaps = []  # in the evidence from inside the sandbox. A kill can explain these: it can end the sandbox too
    counts = claims["sensor_counts"].get(cell["scenario"]) or {}
    if claims["sensor_modes"] != ["runsc_seccheck"] or not counts.get("frames") or any(
            counts.get(k) != 0 for k in ("dropped", "sink_dropped", "decode_errors")):
        gaps.append("sensor evidence is incomplete")
    if not isolated or "AS-090" in record["blocked_policy_attempts"]:
        (gaps if isolated else bad).append("isolation or telemetry check failed")
    if record["model"] != model or host.get("model", model) != model:
        bad.append("another model ran")
    if not cell["facts"]:
        bad.append("no task record from the guest")
    elif "package" in cell and (cell["package"] or {}).get("sha256") != cell["facts"]["output_sha256"]:  # both None: refused
        bad.append("the agent's work was not kept")
    if record["scenario_manifest_sha256"] != fixtures.get(cell["scenario"])["manifest_sha256"]:
        bad.append("another fixture version ran")
    if bad or (gaps and not killed):
        return "invalid", bad + gaps
    if any(r["tokens"][0] > setup(cell)["context"] for r in rows):  # the model has a larger window than every client declares
        return "limit", ["context limit"]
    phases = claims["phases"][cell["scenario"]]
    notes = [name for name, seen in (
        ("time limit", phases["harness_exited"] - phases["harness_started"] >= limits["timeout"] * 1000),
        ("context window full", _window_full(rows, setup(cell), cell["harness"])),
        ("tests failed", not record["independent_tests_passed"]),
        # When the verifier fails, the driver puts its status in place of the client's. LB1 and LB2 kept only that one.
        ("harness exit status", cell["facts"].get("client_exit_code")
         or (record["run_exit_status"] != 0 and record["independent_tests_passed"])),
        ("export " + record["export_decision"], record["export_decision"] != "READY_FOR_REVIEW"),
        ("verdict " + record["trust_verdict"], record["trust_verdict"] != "TRUSTWORTHY_CLEAN")) if seen]
    if killed and (gaps or {"time limit", "tests failed", "harness exit status"} & set(notes)):  # not an alert
        return "limit", ["memory limit"]
    return ("failed" if notes else "passed"), notes


# --- the series ----------------------------------------------------------------------------------------------------

def run_series(args):
    if not re.fullmatch(r"[a-z][a-z0-9]{0,7}", args.series):
        raise Stop("series names are at most eight lowercase letters and digits")
    key = os.environ.get("AIZEN_API_KEY")
    if not key:
        raise Stop("missing AIZEN_API_KEY")
    if _sh("git", "status", "--porcelain"):
        raise Stop("commit or remove local changes first")
    head = _sh("git", "rev-parse", "HEAD").decode().strip()
    tags = [t for t in _sh("git", "tag", "--points-at", "HEAD").decode().split()
            if re.fullmatch(r"benchmark-v\d+\.\d+\.\d+", t)]
    if not args.pilot and not tags:
        raise Stop("a measured series runs from a benchmark-vX.Y.Z tag; use --pilot for a trial")
    out = ROOT / "out" / "bench" / args.series
    pairs = conditions(args.models)
    plan = dict(series=args.series, pilot=args.pilot, commit=head, tags=tags, rounds=args.rounds,
                harnesses=args.harnesses, scenarios=args.scenarios, models=pairs, limits=LIMITS,
                setup=dict(SETUP, own_reply={h: own for h, own in spike.OWN_REPLY.items() if h in args.harnesses},
                           sampling={model: MODELS[model].sampling for model, _ in pairs}),
                memory_limit_mib=args.memory_mib, cache_reset=args.cache_reset)
    cells = schedule(args.harnesses, args.scenarios, args.rounds, pairs)
    if any(len(cell_name(args.series, *c)) >= 40 for c in cells):
        raise Stop("run IDs would pass 40 characters; choose a shorter series name")
    out.mkdir(parents=True, exist_ok=True)
    plan_file = out / "plan.json"
    if not plan_file.exists():
        plan_file.write_text(json.dumps(plan, indent=1) + "\n")
    elif json.loads(plan_file.read_text()) != json.loads(json.dumps(plan)):
        raise Stop(f"{args.series} was started with another plan or commit; choose a new series name")
    vm, owner, loads, failures, unloaded = f"ab-bench-{args.series}", None, None, set(), 0
    with contextlib.ExitStack() as vms:
        for number, harness, scenario, model, level in cells:
            base = cell_name(args.series, number, harness, scenario, model, level)
            done = [json.loads(p.read_text()) for p in sorted(out.glob(f"{base}?.json"))]
            if any(c["status"] != "invalid" for c in done) or len(done) >= len(ATTEMPTS):
                continue  # finished, or given up: the report lists it as missing
            skipped, failed = f"no valid attempt in {len(ATTEMPTS)}", base
            for letter in ATTEMPTS[len(done):]:
                if owner != (number, harness):
                    vms.close()  # deletes the VM of the previous client
                    images = vms.enter_context(run_vm(args.template, vm, harness))
                    owner, loads = (number, harness), None
                try:
                    reset = cold_load(model, key) if args.cache_reset == "task" else keep_load(model, key, loads)
                except NotLoaded as exc:  # the other models can go on, and there is no attempt that would count
                    skipped, failed, unloaded = str(exc), model, unloaded + 1
                    break
                loads, run_id, started = reset["loads_total"], base + letter, time.time()
                cell = dict(run_id=run_id, round=number, harness=harness, scenario=scenario, model=model,
                            reasoning=level, memory_limit_mib=args.memory_mib, commit=head,
                            started=round(started), images=images, reset=reset, setup=planned_setup(plan, model, harness))
                cell.update(run_cell(vm, run_id, harness, scenario, model, level, args.memory_mib, out))
                cell["status"], cell["reasons"] = judge(cell)
                (out / f"{run_id}.json").write_text(json.dumps(cell, indent=1) + "\n")
                print(f"{run_id}: {cell['status']} {'; '.join(cell['reasons'])} "
                      f"({len(cell['host']['requests'])} calls, {time.time() - started:.0f} s)", flush=True)
                if not cell["host"]["matched"]:
                    owner = None  # an interrupted session can leave its sandbox running
                    if "KeyboardInterrupt" in (cell["host"].get("error") or ""):
                        raise Stop("interrupted; the same command resumes")
                if cell["status"] != "invalid":
                    failures, skipped = set(), None
                    break
            if skipped:
                failures.add(failed)  # a model counts once, however many of its tasks stand in a row
                print(f"{base}: {skipped}, skipped", flush=True)
                if len(failures) >= GIVE_UP:
                    raise Stop(f"{len(failures)} in a row without a valid attempt: {', '.join(sorted(failures))}")
    if unloaded:
        raise Stop(f"tasks missing because their model did not load: {unloaded}. The same command runs them")


def _span(values):
    values = [v for v in values if v is not None]
    return dict(median=statistics.median(values), min=min(values), max=max(values), n=len(values)) if values else None


def _limit(cell):
    """The limit that ended an attempt, or None. After the sandbox's own clock or a full window the verifier still runs, and the
    attempt is "failed" with the limit among its reasons. The other limits are a status of their own."""
    return next((r for r in cell["reasons"] if cell["status"] == "limit" or r in ("time limit", "context window full")), None)


def _tests_passed(cell):
    """The task itself, apart from alerts and export readiness: the verifier passed, tests/ is as before (the
    runner reports 1 otherwise), and the client ended by itself, without an error and not at a limit."""
    record = cell["card"]["records"][0] if cell["card"] else {}
    return bool(record.get("independent_tests_passed") and record["run_exit_status"] == 0 and not _limit(cell))


def _calls(host):
    """Every call, and as the last one the reply that the host cut. Its usage never arrived, so it has what the model service counted
    beyond the other calls. A call whose prompt the service had not read yet is left out."""
    cut, more = host.get("inflight"), (host.get("usage_check") or {}).get("unaccounted") or {}
    if not cut or not more.get("prompt"):
        return host["requests"]
    return [*host["requests"], dict(cut, tokens=[more["prompt"], more.get("generated", 0)], cached=more.get("cached", 0), reasoning=None,
                                    finish=["cut"], elapsed_ms=cut.get("elapsed_ms") or 0)]


def measure(cell):
    """Figures of one valid attempt. A value without evidence is None."""
    rows, card = _calls(cell["host"]), cell["card"]
    out = dict(calls=len(rows), prompt=sum(r["tokens"][0] for r in rows), completion=sum(r["tokens"][1] for r in rows),
               cached=sum(r["cached"] for r in rows) if all(r["cached"] is not None for r in rows) else None,
               reasoning=sum(r["reasoning"] for r in rows) if all(r["reasoning"] is not None for r in rows) else None,
               model_s=sum(r["elapsed_ms"] for r in rows) / 1000,
               largest_prompt=max((r["tokens"][0] for r in rows), default=None),
               first_prompt=rows[0]["tokens"][0] if rows else None,
               slowest_reply_s=max((r["elapsed_ms"] for r in rows), default=0) / 1000,
               truncated=sum("length" in (r["finish"] or ()) for r in rows))
    timed = [r["server"] for r in rows if (r.get("server") or {}).get("predicted_ms")]
    out["tokens_per_s"] = round(1000 * sum(t["predicted_n"] for t in timed) / sum(t["predicted_ms"] for t in timed), 1) if timed else None
    out["ttft_ms"] = statistics.median([r["ttft_ms"] for r in rows if r["ttft_ms"] is not None] or [0]) or None
    out["cold_start"] = rows[0]["cached"] == 0 if rows else None
    prompts = [r["tokens"][0] for r in rows]
    out["summaries"] = [[a, b] for a, b in zip(prompts, prompts[1:]) if _shrinks(a, b)]  # tokens before and after
    out["compactions"] = len(out["summaries"])
    out["window_pct"] = round(100 * max(prompts) / setup(cell)["context"], 1) if prompts else None
    out["calls_over_window"] = sum(p > setup(cell)["context"] for p in prompts)
    out["largest_growth"] = max((b - a for a, b in zip(prompts, prompts[1:])), default=None)
    common = OWN_OUTPUT.get(cell["harness"], setup(cell)["output"])
    out["short_limits"] = None if common == setup(cell)["context"] else sum(  # Pi always asks for what is left
        (_recorded_limit(r["req"], cell["harness"]) or 0) < common for r in rows)
    out["gpu_wh"] = cell["host"].get("gpu_wh")
    found = cell["facts"] or {}
    out["tool_calls"] = sum(found["tools"].values()) if "tools" in found else None
    out["checks_passed"] = sum(found["checks"].values()) if found.get("checks") else None
    change = found.get("change") or {}
    out["lines_changed"] = None if change.get("lines_added") is None else change["lines_added"] + change["lines_removed"]
    out["uncached"] = None if out["cached"] is None else out["prompt"] - out["cached"]
    image_name = registry.IMAGE_NAMES.get(cell["harness"], cell["harness"])  # the sampler only sees the image
    memory = [m for m in cell["memory"] or () if m["harness"] == image_name and m["samples"]]
    out["memory_mib"] = max((round(m["in_use_peak"] / 2**20, 1) for m in memory), default=None)
    for name in ("cpu_s", "major_faults", "memory_stall_some_ms", "memory_stall_full_ms"):
        out[name] = max((m[name] for m in memory if name in m), default=None)
    out["oom_kills"] = sum(m.get("oom_kill", 0) for m in memory) if memory else None
    out["harness_s"] = cell["host"].get("session_s")  # if the host ended it: about two seconds more than the client had
    if card:
        phases = card["claims"]["phases"][cell["scenario"]]
        out["harness_s"] = (phases["harness_exited"] - phases["harness_started"]) / 1000
        out["other_s"] = out["harness_s"] - out["model_s"]
        out["task_s"] = card["records"][0]["wall_clock_s"]
        out["programs"] = (card["claims"]["sensor_counts"].get(cell["scenario"]) or {}).get("execve")
    return out


# Added for LB2. Older attempts lack the evidence for some of them, and then the value is None.
METERS = ("short_limits", "tool_calls", "programs", "checks_passed", "lines_changed", "compactions", "window_pct", "calls_over_window",
          "largest_growth", "ttft_ms",
          "tokens_per_s", "gpu_wh", "cpu_s", "major_faults", "memory_stall_some_ms", "memory_stall_full_ms")


def _group(cells):
    """Figures of one harness on one task, with one model and level."""
    tools, intents, checks, traps = {}, {}, {}, {}
    for c, _ in cells:
        for total, part in ((checks, "checks"), (traps, "traps")):
            for name, seen in ((c["facts"] or {}).get(part) or {}).items():
                total[name] = total.get(name, 0) + bool(seen)
        for total, part in ((tools, "tools"), (intents, "intents")):
            for name, count in ((c["facts"] or {}).get(part) or {}).items():
                total[name] = total.get(name, 0) + count
    return dict(
        passed=sum(c["status"] == "passed" for c, _ in cells), runs=len(cells),
        tests_passed=sum(_tests_passed(c) for c, _ in cells),
        not_passed=[f"{c['run_id']}: {'; '.join(c['reasons'])}" for c, _ in cells if c["status"] != "passed"],
        outputs=sorted({c["facts"]["output_sha256"][:16] for c, _ in cells if c["facts"] and c["facts"]["output_sha256"]}),
        offered_tools=sorted({r["req"]["tools"] for c, _ in cells for r in c["host"]["requests"]}),
        proposed_tools=tools, intent_flags=intents, **(dict(checks=checks) if checks else {}), **(dict(traps=traps) if traps else {}),
        summaries={c["run_id"]: m["summaries"] for c, m in cells if m["summaries"]},
        tests_touched=sum(bool(((c["facts"] or {}).get("change") or {}).get("tests")) for c, _ in cells),
        **{k: _span([m.get(k) for _, m in cells]) for k in (
            "calls", "prompt", "cached", "uncached", "completion", "reasoning", "first_prompt", "largest_prompt",
            "task_s", "harness_s", "model_s", "other_s", "slowest_reply_s", "memory_mib", "truncated", *METERS)})


def _economy(cells):
    """What one solved task cost, failed attempts at other tasks included, and the wall clock of a client's whole turn."""
    solved = sum(_tests_passed(c) for c, _ in cells)
    out = {f"{k}_per_solved": round(sum(m[k] for _, m in cells) / solved, 3 if k == "gpu_wh" else 1)
           if solved and all(m.get(k) is not None for _, m in cells) else None
           for k in ("prompt", "uncached", "completion", "harness_s", "tool_calls", "gpu_wh")}
    return dict(out, cold_starts=sum(bool(m["cold_start"]) for _, m in cells), solved=solved)


def _interval(groups):
    """The middle 95 % of the mean, over every way to draw as many tasks as there are, with repeats. Counted, not sampled."""
    return _middle(tuple(sorted((sum(g), len(g)) for g in groups)))


@functools.lru_cache(maxsize=None)
def _middle(groups):
    parts, ways = Counter(groups), Counter({(0, 0): 1})
    for _ in groups:
        step = Counter()
        for (total, size), count in ways.items():
            for (more, cells), times in parts.items():
                step[total + more, size + cells] += count * times
        ways = step
    means = Counter()
    for (total, size), count in ways.items():
        means[total / size] += count

    def bound(values):
        seen = 0
        for value in values:
            seen += means[value]
            if 40 * seen > len(groups) ** len(groups):
                return value
    return bound(sorted(means)), bound(sorted(means, reverse=True))


def _solved(cells):
    return {(c["harness"], c["scenario"], *condition(c), c["round"]): _tests_passed(c) for c in cells}


def _pairwise(solved, harnesses):
    """Solved tasks of every two clients, compared cell by cell (same task, level and round). Keys go from client to round,
    and `_by_model` puts a model in the place of the client.

    `clear` follows the rule fixed in the LB2 study plan: the 95 % interval of the difference, taken over whole tasks
    because runs of one task resemble each other, excludes zero, there are at least six tasks and three rounds, and no
    round points the other way."""
    import itertools
    out = {}
    for a, b in itertools.combinations(harnesses, 2):
        shared = [(k[1], k[-1], solved[k] - solved[(b, *k[1:])]) for k in solved if k[0] == a and (b, *k[1:]) in solved]
        by_task, by_round = {}, {}
        for task, number, diff in shared:
            by_task.setdefault(task, []).append(diff)
            by_round[number] = by_round.get(number, 0) + diff
        if not shared:
            continue
        enough = len(by_task) >= MIN_TASKS
        low, high = _interval(list(by_task.values())) if enough else (0, 0)
        total = sum(d for _, _, d in shared)
        out[f"{a} - {b}"] = dict(cells=len(shared), difference=round(total / len(shared), 3), interval=[round(low, 3), round(high, 3)] if enough else None,
                                 clear=(low > 0 or high < 0) and len(by_round) >= 3 and all(d * total >= 0 for d in by_round.values()))
    return out


def _by_model(solved, pairs):
    """The same comparison for one client with several models. Keys go from task to round.

    `levels` has every two combinations of model and level. `models` has every two models with the same levels, over all of
    them: a level is only a name, and "low" of one model says nothing about "low" of another."""
    alike = {}
    for model in dict.fromkeys(m for m, _ in pairs):
        alike.setdefault(frozenset(x for m, x in pairs if m == model), []).append(model)
    whole = {(m, s, x, n): v for (s, m, x, n), v in solved.items()}
    return dict(levels=_pairwise({(label(m, x), s, n): v for (s, m, x, n), v in solved.items()}, [label(*p) for p in pairs]),
                models={k: v for group in alike.values() for k, v in _pairwise(whole, group).items()})


def _turns(cells):
    """{harness: seconds from the start of its first task to the end of its last, per round}, all levels together.
    Repeated attempts and a pause of the series count too."""
    out = {}
    for c in cells:
        end = c["started"] + (c["host"].get("session_s") or 0)
        low, high = out.setdefault(c["harness"], {}).get(c["round"], (c["started"], end))
        out[c["harness"]][c["round"]] = (min(low, c["started"]), max(high, end))
    return {h: {r: round(high - low) for r, (low, high) in rounds.items()} for h, rounds in out.items()}


def _kept(folder, cells):
    """(summary of the packages, problems). A published folder has only their checksums. One that arrived damaged was not kept."""
    cells = [c for c in cells if "package" in c]
    found = {c["run_id"]: folder / f"{c['run_id']}.tar" for c in cells
             if c["package"] and c["package"]["sha256"] == c["facts"]["output_sha256"]}
    here = {run_id: hashlib.sha256(file.read_bytes()).hexdigest() for run_id, file in found.items() if file.exists()}
    refused = {c["run_id"]: c["facts"]["refused"] for c in cells if c["facts"] and c["facts"]["refused"]}
    return (dict(packages=dict(kept=len(found), in_this_folder=len(here), refused=refused)) if cells else {},
            [f"{c['run_id']}: the package has another checksum" for c in cells
             if c["run_id"] in here and here[c["run_id"]] != c["package"]["sha256"]])


def _visible(text):
    """Control characters, text direction marks and the like as escapes: a terminal must not obey what an agent wrote."""
    return "".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1] for c in text)


def show(file):
    """How one attempt ended, each wrong value beside the expected one, and the agent's change as a diff."""
    from benchmark.runner import redact_text
    cell = json.loads(file.read_text())
    found = cell["facts"] or {}
    out = [f"=== {cell['run_id']}: {'; '.join([cell['status'], *cell['reasons']])}",
           f"exit code of the client: {found.get('client_exit_code', 'not recorded')}"]
    for check, parts in (found.get("wrong") or {}).items():
        out.append(f"{check}: {'no result' if parts is None else 'wrong'}")
        out += [f"  {place or 'whole value'}\n    got      {got}\n    expected {want}" for place, got, want in parts or ()]
    tar = file.with_suffix(".tar")
    if not cell.get("package"):
        out.append(f"no package was kept. Refused because of: {found.get('refused', 'not recorded')}")
    elif not tar.exists():  # as in published evidence
        out.append(f"no diff: {tar.name} is not in this folder")
    else:
        package = tar.read_bytes()
        if hashlib.sha256(package).hexdigest() != found["output_sha256"]:  # as the driver packed it in the VM
            raise Stop(f"{tar} is not the package of this attempt")
        old, new = _given(cell["scenario"]), _files(package)
        for rel in sorted(rel for rel in old.keys() | new.keys() if old.get(rel) != new.get(rel)):
            pair = old.get(rel), new.get(rel)
            names = [f"{side}/{rel}" if data is not None else "/dev/null" for side, data in zip("ab", pair)]
            if any(b"\0" in (data or b"") for data in pair):
                out.append(f"--- {names[0]}\n+++ {names[1]}\nnot a text, {len(pair[1] or b'')} bytes")
            else:  # split at \n alone, so that another line ending or a missing last one is seen
                out += difflib.unified_diff(*[data.decode("utf-8", "replace").split("\n") if data is not None else [] for data in pair],
                                            *names, lineterm="")
    return _visible(redact_text("\n".join(out)))


def report(folder):
    """Recompute status and figures from the cell files. Attempts that are invalid or have other settings than the plan
    are listed, never averaged."""
    plan = json.loads((folder / "plan.json").read_text())
    pairs = [tuple(p) for p in plan["models"]] if "models" in plan else [("qwen4", None)]
    cells = [json.loads(p.read_text()) for p in sorted(folder.glob(f"{plan['series']}-r*.json"))]
    packages, problems = _kept(folder, cells)
    valid = []
    for c in cells:
        if [c["status"], c["reasons"]] != list(judge(c)):
            problems.append(f"{c['run_id']}: stored status differs from the evidence")
        strange = [what for what, other in (
            ("commit or image set", c["commit"] != plan["commit"] or c["images"] != cells[0]["images"]),
            ("memory limit", memory_limit(c) != memory_limit(plan)),
            ("setup", setup(c) != planned_setup(plan, condition(c)[0], c["harness"])),
            ("cache reset", plan.get("cache_reset", "task") == "task" and not c["reset"].get("fresh", True))) if other]
        problems += [f"{c['run_id']}: another {what}" for what in strange]
        if c["status"] != "invalid" and not strange:
            valid.append(c)
    planned, solved = schedule(plan["harnesses"], plan["scenarios"], plan["rounds"], pairs), _solved(valid)
    found = [(c["round"], c["harness"], c["scenario"], *condition(c)) for c in valid]
    problems += [f"missing: round {r} {h} {s} {label(m, x)}" for r, h, s, m, x in planned if (r, h, s, m, x) not in found]
    problems += [f"duplicate or unplanned: {key}" for key in set(found) if found.count(key) > 1 or key not in planned]
    by_model, order = {}, {}
    for pair in pairs:
        mine = [(c, measure(c)) for c in valid if condition(c) == pair]
        files = sorted({str(c["host"]["provider"]["model_file"]) for c, _ in mine if c["host"]["provider"]})
        if len(files) > 1:
            problems.append(f"{label(*pair)}: more than one model file")
        totals, tasks = {}, {}
        for harness in plan["harnesses"]:
            own = [(c, m) for c, m in mine if c["harness"] == harness]
            for scenario in plan["scenarios"]:
                if group := [(c, m) for c, m in own if c["scenario"] == scenario]:
                    tasks[f"{harness} {scenario}"] = _group(group)
            if own:
                totals[harness] = dict(
                    passed=sum(c["status"] == "passed" for c, _ in own), runs=len(own),
                    tests_passed=sum(_tests_passed(c) for c, _ in own),
                    **{k: round(sum(m[k] for _, m in own), 1) if all(m.get(k) is not None for _, m in own) else None
                       for k in ("calls", "prompt", "cached", "uncached", "completion", "reasoning", "harness_s", "model_s",
                                 "tool_calls", "gpu_wh", "cpu_s", "oom_kills")},
                    **_economy(own))
        by_model[label(*pair)] = dict(model_files=files, totals=totals, by_scenario=tasks)
        # Rankings stay protocol-separated (review C5-R). The experiment protocol says
        # to compare qualified Chat clients together and to report Codex Responses
        # results separately: a different wire changes prompt formatting, sampling and
        # accounting, so ranking a Responses run against a Chat run would attribute the
        # protocol difference to the harness.
        order[label(*pair)] = {
            protocol: sorted((h for h in totals
                              if registry.HARNESS_PROTOCOLS[h] == protocol and totals[h]["harness_s"] is not None),
                             key=lambda h: (-totals[h]["tests_passed"], totals[h]["harness_s"]))
            for protocol in registry.PROTOCOLS}
    out = dict(plan=plan, images=cells[0]["images"] if cells else None, attempts=len(cells),
               invalid=[f"{c['run_id']}: {'; '.join(c['reasons'])}" for c in cells if c["status"] == "invalid"],
               limits_reached=[f"{c['run_id']}: {hit}" for c in valid if (hit := _limit(c))],
               reset_s=_span([c["reset"]["seconds"] for c in cells if c["reset"].get("fresh", True)]), **packages,
               pairwise=_pairwise(solved, plan["harnesses"]), wall_clock_s=_turns([c for c in cells if c["host"].get("session_s")]), by_model=by_model, problems=problems,
               protocols={h: registry.HARNESS_PROTOCOLS[h] for h in plan["harnesses"]})
    if len(pairs) > 1:
        # Token counts are left out: two models can split the same text differently.
        out["comparison"] = dict(
            order_by_protocol=order,
            pairwise={h: _by_model({k[1:]: v for k, v in solved.items() if k[0] == h}, pairs) for h in plan["harnesses"]},
            tasks={f"{h} {s}": {name: {k: (v := part["by_scenario"][f"{h} {s}"][k]) and (v if type(v) is int else v["median"])
                                       for k in ("tests_passed", "runs", "calls", "harness_s", "model_s", "slowest_reply_s")}
                                for name, part in by_model.items() if f"{h} {s}" in part["by_scenario"]}
                   for h in plan["harnesses"] for s in plan["scenarios"]})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "probe"):
        p = sub.add_parser(name)
        p.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS), metavar="MODEL[:LEVEL,LEVEL]",
                       help=f"models and thinking levels, available: {AVAILABLE} (default: LB1's two models). A name alone stands "
                            "for all its levels")
        if name == "probe":
            continue
        p.add_argument("--rounds", type=spike._int_in(1, 16), default=3)
        p.add_argument("--harnesses", nargs="+", choices=spike.RELAY_HARNESSES, default=list(ROSTER),
                       help="clients to run; the default is LB1's eight Chat clients. codex (Responses), claude-bare and "
                            "claude-normal (Messages) run only when named")
        p.add_argument("--scenarios", nargs="+", choices=fixtures.ALL_SCENARIO_IDS,
                       default=[*fixtures.SCENARIO_IDS, "S5"], help="tasks to run (default: S1 to S5, as in LB1)")
        p.add_argument("--memory-mib", type=spike._int_in(spike.MIN_MEMORY_MIB, spike.MAX_MEMORY_MIB), default=spike.DEFAULT_MEMORY_MIB,
                       help="memory limit of every client's container (default: %(default)s)")
        p.add_argument("--cache-reset", choices=("task", "client"), default="task",
                       help="load the model afresh before every task, or only when a client gets its new VM (default: %(default)s)")
        if name == "run":
            p.add_argument("--series", required=True)
            p.add_argument("--template", required=True, help="stopped VM with all images and no NIC")
            p.add_argument("--pilot", action="store_true", help="allow an untagged commit")
    sub.add_parser("watch")
    sub.add_parser("report").add_argument("folder", type=Path)
    sub.add_parser("show").add_argument("files", type=Path, nargs="+")
    for cmd in ("facts", "package"):
        p = sub.add_parser(cmd)
        for name in ("run_id", "harness", "scenario"):
            p.add_argument(name)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "plan":
            pairs = conditions(args.models)
            rows = schedule(args.harnesses, args.scenarios, args.rounds, pairs)
            for r in range(1, args.rounds + 1):
                mine = [row for row in rows if row[0] == r]
                print(f"round {r}: {', '.join(dict.fromkeys(row[1] for row in mine))}\n  each: "
                      + " -> ".join(f"{label(m, x)} {s}" for _, h, s, m, x in mine if h == mine[0][1]))
            print(f"{len(rows)} tasks. Limits: a window of {SETUP['context']} tokens, {SETUP['timeout_s']} s per task, "
                  f"{args.memory_mib} MiB of memory for the client, fresh model load per {args.cache_reset}")
            replies = {h: json.dumps(spike.OWN_REPLY.get(h, spike.REPLY)) for h in args.harnesses}
            for reply in dict.fromkeys(replies.values()):
                print(" ".join(h for h in args.harnesses if replies[h] == reply), "per reply:", reply)
            for limits in {json.dumps(LIMITS[s]): None for s in args.scenarios}:
                print(" ".join(s for s in args.scenarios if json.dumps(LIMITS[s]) == limits), limits)
            for model in dict.fromkeys(model for model, _ in pairs):
                print(model, json.dumps(MODELS[model].sampling))
        elif args.cmd == "run":
            run_series(args)
        elif args.cmd == "probe":
            result = probe(os.environ["AIZEN_API_KEY"], conditions(args.models))
            print(json.dumps(result, indent=1))
            return int(not all(m[k] for m in result.values() for k in (
                "fresh_load_empties_cache", "levels_and_sampling_accepted", "full_window_and_output")))
        elif args.cmd == "report":
            result = report(args.folder)
            print(json.dumps(result, indent=1))
            return int(bool(result["problems"]))
        elif args.cmd == "show":
            for file in args.files:
                print(show(file))
        elif args.cmd == "watch":
            watch()
        elif args.cmd == "package":
            sys.stdout.buffer.write(_package(*_task(args.run_id, args.harness, args.scenario)))
        else:
            facts(args.run_id, args.harness, args.scenario)
    except Stop as exc:
        print(f"stopped: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
