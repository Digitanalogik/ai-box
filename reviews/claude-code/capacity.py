"""Host: what does a computer need to run N clients at once? (ADR-0009)

  python3 -B reviews/claude-code/capacity.py TEMPLATE claude-normal 1 2 5 10 > FILE                    scripted, no GPU
  python3 -B reviews/claude-code/capacity.py TEMPLATE claude-normal 1 5 10 --live qwen4:low > FILE     needs the GPU
  python3 -B reviews/claude-code/capacity.py TEMPLATE grok-build 1 2 5 --memory-mib 1024 > FILE        a larger limit

Starts one VM with 16 CPUs and 24 GiB and runs N complete sessions in it at the same time. Each has its own relay,
gateway, sensor, gVisor sandbox and verifier. Scripted sessions run S1 and stretch the last reply, so that all N are up
together. Live sessions run S5 and share one model service. Its counters then cover all sessions, so usage is matched
call by call but not settled. Memory is what the VM uses above its idle state (MemTotal - MemAvailable, without the
page cache). `clients_mib` is the part of the clients' own containers, sandbox included. `together` is how many of them
were up at the same moment.
"""
import argparse, json, os, statistics, subprocess, sys  # noqa: E401
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools import bench_series as series, m2_d1_spike as spike  # noqa: E402

VM, SLOW_S = "ab-bench-capacity", 12
SIZE = {"limits.cpu": "16", "limits.memory": "24GiB"}
SESSION = """
import contextlib, json, os, sys
from unittest import mock
sys.path[:0] = [".", "reviews/live-benchmark"]
import rehearse
from tools import bench_series as series, m2_d1_spike as spike
vm, run_id, harness, scenario, model, level, live, memory = sys.argv[1:]
scripted = mock.patch("http.client.HTTPConnection", rehearse.Service) if live == "no" else contextlib.nullcontext()
with scripted:
    if live == "no":
        os.environ["AIZEN_API_KEY"] = "sk-scripted-not-real"
        series.cold_load(model, "")
    limits = series.LIMITS[scenario]
    try:
        ledger = spike.run_pi(run_id, False, vm, harness, limits["budget"], limits["max_calls"], limits["timeout"], (scenario,), model, level, int(memory))
    except spike.SessionAborted as exc:
        ledger = exc.ledger
rows = ledger["requests"]
print(json.dumps(dict(matched=ledger["matched"], error=ledger.get("error"), calls=len(rows), tokens=[r["tokens"] for r in rows],
                      model_s=sum(r["elapsed_ms"] for r in rows) / 1000, ttft_ms=[r["ttft_ms"] for r in rows])))
"""
SAMPLER = r"""
import glob, json, os, select, subprocess, sys, time
def vm_memory():
    rows = {line.split(":")[0]: int(line.split()[1]) * 1024 for line in open("/proc/meminfo")}
    return rows["MemTotal"] - rows["MemAvailable"]
def busy():
    ticks = [int(v) for v in open("/proc/stat").readline().split()[1:9]]
    return sum(ticks) - ticks[3] - ticks[4]
def is_client(path):
    cid = path.rsplit("docker-", 1)[1][:-6]
    return "/harness-" in subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}}", cid], capture_output=True, text=True).stdout
def usage(path):
    try:
        stat = dict(line.split() for line in open(path + "/memory.stat"))
        return int(stat["anon"]) + int(stat["shmem"]), int(open(path + "/pids.peak").read())
    except (OSError, KeyError, ValueError):
        return None
idle, ticks, rows, known = vm_memory(), busy(), [], {}
while not select.select([sys.stdin], [], [], 0.2)[0]:
    paths = glob.glob("/sys/fs/cgroup/system.slice/docker-*.scope")
    known.update({path: is_client(path) for path in paths if path not in known})
    clients = [c for c in map(usage, filter(known.get, paths)) if c]
    rows.append((vm_memory() - idle, len(clients), sum(c[0] for c in clients), max((c[0] for c in clients), default=0), max((c[1] for c in clients), default=0)))
mib = lambda value: round(value / 2**20)
print(json.dumps(dict(together=max(r[1] for r in rows), vm_idle_mib=mib(idle), vm_above_idle_mib=mib(max(r[0] for r in rows)), clients_mib=mib(max(r[2] for r in rows)),
    largest_client_mib=mib(max(r[3] for r in rows)), pids_peak=max(r[4] for r in rows), cpu_s=round((busy() - ticks) / os.sysconf("SC_CLK_TCK"), 1))))
"""


def measure(harness, count, live, name, memory):
    model, level = (live or "qwen4:low").split(":")
    scenario = "S5" if live else "S1"
    if live:
        series.cold_load(model, os.environ["AIZEN_API_KEY"])
    sampler = subprocess.Popen(["incus", "exec", "-T", f"local:{VM}", "--", "python3", "-c", SAMPLER], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    env = dict(os.environ, REHEARSE_SLOW_S=str(SLOW_S))

    def session(index):
        run_id = f"cap{name}-{index}"
        done = subprocess.run([sys.executable, "-B", "-c", SESSION, VM, run_id, harness, scenario, model, level, "yes" if live else "no", str(memory)],
                              cwd=ROOT, env=env, capture_output=True, text=True)
        if done.returncode:
            return dict(matched=False, error=done.stderr[-200:], calls=0, tokens=[], model_s=0, ttft_ms=[]), None
        run = json.loads(done.stdout)
        return run, json.loads(series._guest(VM, "cat", f"out/benchmark/{run_id}/scorecard.json")) if run["matched"] else None
    with ThreadPoolExecutor(count) as pool:
        results = list(pool.map(session, range(count)))
    use = json.loads(sampler.communicate(timeout=60)[0])
    runs, cards = [r for r, _ in results], [c for _, c in results if c]
    phases = [c["claims"]["phases"][scenario] for c in cards]
    work = [(p["harness_exited"] - p["harness_started"]) / 1000 for p in phases]
    records = [c["records"][0] for c in cards]
    first = [t for r in runs for t in r["ttft_ms"] if t is not None]
    out = dict(sessions=count, scenario=scenario, matched=sum(r["matched"] for r in runs), errors=sorted({r["error"] for r in runs if r["error"]}),
               clean=sum(r["trust_verdict"] == "TRUSTWORTHY_CLEAN" and r["independent_tests_passed"] is True for r in records),
               calls=sum(r["calls"] for r in runs), **use, client_time_s=dict(median=round(statistics.median(work), 1), max=round(max(work), 1)) if work else None)
    if live:
        out.update(model_time_s_median=round(statistics.median(r["model_s"] for r in runs), 1), first_token_ms_median=statistics.median(first) if first else None,
                   prompt_tokens=sum(t[0] for r in runs for t in r["tokens"]), output_tokens=sum(t[1] for r in runs for t in r["tokens"]))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("template")
    parser.add_argument("harness")
    parser.add_argument("sessions", type=int, nargs="+")
    parser.add_argument("--live", metavar="MODEL:LEVEL")
    parser.add_argument("--memory-mib", type=int, default=spike.DEFAULT_MEMORY_MIB, help="limit of each client (default: %(default)s)")
    args = parser.parse_args()
    big, out = f"{args.template}-big", []
    settings = [part for item in SIZE.items() for part in ("-c", "=".join(item))]
    with series.copied(args.template, big, *settings), series.run_vm(big, VM, args.harness):
        measure(args.harness, 1, None, "warm", args.memory_mib)  # the first session also loads files that later ones find in memory
        for count in args.sessions:
            out.append(measure(args.harness, count, args.live, str(count), args.memory_mib))
            print(json.dumps(out[-1]), file=sys.stderr, flush=True)
    print(json.dumps(dict(harness=args.harness, live=args.live, memory_limit_mib=args.memory_mib, vm=SIZE, runs=out), indent=1))


if __name__ == "__main__":
    main()
