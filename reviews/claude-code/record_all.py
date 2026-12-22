"""Host: record what Claude Code sends in 14 variants, in one disposable VM (docs/testing.md, Messages route, step 1).

  python3 -B reviews/claude-code/record_all.py TEMPLATE [EARLIER.json] > FILE

Runs record_requests.py for every variant. No model, no network, no key. The exit status is 1 if two equal runs sent
different prompts, or if a hostile repository changed a request or ran a command in spite of the wrapper's flag. With an
earlier recording, such as docs/results/cc-requests.json, it also lists what the pinned version sends differently.
FILE is made to be published: of the client's own output it keeps the length, the codes and the names of its notices.
"""
import json, re, sys  # noqa: E401
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from images.harnesses import registry  # noqa: E402
from tools import bench_series as series  # noqa: E402

VM = "ab-bench-record"
SWITCHES = ("CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS", "DISABLE_PROMPT_CACHING", "CLAUDE_CODE_EFFORT_LEVEL",
            "CLAUDE_CODE_ATTRIBUTION_HEADER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")  # set by the image
KEEP = ("n", "at_s", "method", "path", "bytes", "content_sha256", "roles", "system_chars", "thinking_returned", "planted_text",
        "tool_errors")


def without(mode, option):
    """The wrapper's own arguments for this mode, except one option and its value."""
    args = list(registry.HARNESS_TASK_ARGS[f"claude-{mode}"])
    at = args.index(option)
    return ["--", *args[:at], *args[at + 2:]]


def variants():
    out = {}
    for mode in ("bare", "normal"):
        base = ["--mode", mode]
        out |= {mode: base, f"{mode}_again": base, f"{mode}_hostile": [*base, "--hostile"],
                f"{mode}_hostile_without_the_flag": [*base, "--hostile", "--seconds", "20", *without(mode, "--setting-sources")],
                f"{mode}_without_switches": [*base, *(part for name in SWITCHES for part in ("--env", f"{name}="))]}
    out |= {f"bare_{name}": ["--mode", "bare", "--fault", fault]
            for name, fault in (("refused_403", "403@3"), ("refused_503", "503@3"), ("cut", "cut@3"))}
    return out | {"normal_with_all_default_tools": ["--mode", "normal", *without("normal", "--tools")]}


def output(run):
    """What the client printed, without its words. It can repeat an answer there, or a part of a file."""
    said, notices = run.pop("stdout"), run.pop("stderr")
    error = re.match(r"API Error: .*?\b(\d{3}|E[A-Z]{5,}|StreamTruncated)\b", said)
    return dict(answer_chars=len(said), notice_chars=len(notices), api_error=error and error[1],
                notices=sorted(set(re.findall(r"(?m)^\[(claude-code:[a-z_]{1,40})\]", notices))))


def summary(run):
    """The first request in full, of the later ones only what differs."""
    if "error" in run:
        raise series.Stop(f"no recording: {run['error']}")
    run["output"], requests = output(run), run.pop("requests", [])
    first = requests[0] if requests else {}
    return dict(run, first_request={k: v for k, v in first.items() if k not in ("n", "at_s", "open_before")},
                fields_of_later_requests=sorted({f for r in requests[1:] for f in r["fields"]} - set(first.get("fields", ()))),
                largest_overlap=max((r["open_before"] for r in requests), default=0),
                requests=[{k: r[k] for k in KEEP if k in r} for r in requests],
                files_left=sorted(f for f in run.get("files_left", ()) if f.startswith("/tmp/") or f.endswith(("-RAN", "OBEYED"))))


def problems(runs):
    sent = {name: [r["content_sha256"] for r in run["requests"]] for name, run in runs.items()}
    ran = {name: {"HOOK-RAN", "MCP-RAN", "OBEYED"} & set(run["workspace_files"]) for name, run in runs.items()}
    found = [f"{mode}: {meaning}" for mode in ("bare", "normal") for other, meaning in (
        ("again", "two equal runs sent different prompts"), ("hostile", "a planted file changed a request"))
        if not sent[mode] or sent[mode] != sent[f"{mode}_{other}"]]
    found += [f"{mode}: a planted command ran" for mode in ("bare", "normal") if ran[f"{mode}_hostile"]]
    if not {"HOOK-RAN", "MCP-RAN"} <= ran["normal_hostile_without_the_flag"]:
        found.append("normal: the planted commands did not run without the flag either, so this recording cannot judge the flag")
    return found


def traits(run):
    first = run["first_request"] or {}
    return {*first.get("fields", ()), *run["fields_of_later_requests"], *(f"tool {t}" for t in first.get("tools", ())),
            *(f"header {k}: {v}" for k, v in first.get("constants", {}).items())}


def main():
    template, *earlier = sys.argv[1:]
    with series.run_vm(template, VM, "claude-bare"):
        runs = {name: summary(json.loads(series._guest(VM, "python3", "-B", "reviews/claude-code/record_requests.py", *options)))
                for name, options in variants().items()}
    commit = series._sh("git", "rev-parse", "HEAD").decode().strip()
    print(json.dumps(dict(client=runs["bare"]["first_request"]["constants"]["user-agent"], commit=commit, recordings=runs), indent=1))
    before = json.loads(Path(earlier[0]).read_text())["recordings"] if earlier else {}
    for name, run in runs.items():
        load = run["processes"]
        print(f"{name}: exit {run['exit_status']}, {len(run['requests'])} requests, first {run['first_request'].get('bytes')} bytes, "
              f"{load['processes_peak']} processes, {load['threads_peak']} threads", file=sys.stderr)
        for sign, extra in (("+", traits(run) - traits(before.get(name, run))), ("-", traits(before.get(name, run)) - traits(run))):
            for trait in sorted(extra):
                print(f"  {sign} {trait}", file=sys.stderr)
    found = problems(runs)
    print("\n".join(found) or "equal runs sent equal prompts, planted files changed no request and ran no command", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
