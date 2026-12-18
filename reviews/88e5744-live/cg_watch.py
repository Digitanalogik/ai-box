"""VM root: sample every Docker container's cgroup (pids, memory) every 50 ms until a stop file appears.
Reads only cgroup files and `docker inspect` labels; never enters a sandbox. Prints JSON per container."""
import glob, json, os, subprocess, sys, time

stop, seen, t0 = sys.argv[1], {}, time.time()


def num(path):
    try:
        with open(path) as f:
            return int(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


while not os.path.exists(stop) and time.time() - t0 < 3600:
    for d in glob.glob("/sys/fs/cgroup/system.slice/docker-*.scope") + glob.glob("/sys/fs/cgroup/docker/*"):
        cid = os.path.basename(d).removeprefix("docker-").removesuffix(".scope")
        pids = num(d + "/pids.current")
        if pids is None:
            continue
        e = seen.get(cid)
        if e is None:
            fmt = '{{.Config.Image}}|{{.HostConfig.Runtime}}|{{index .Config.Labels "sandbox.task_id"}}|{{.HostConfig.PidsLimit}}'
            info = subprocess.run(["docker", "inspect", "-f", fmt, cid], capture_output=True, text=True).stdout.strip()
            e = seen[cid] = dict(zip(("image", "runtime", "task", "pids_limit"), info.split("|")),
                                 cgroup=d.split("/sys/fs/cgroup/")[1].split("/")[0], first_s=round(time.time() - t0, 2),
                                 samples=0, pids_max=0, mem_max=0)
        e["samples"] += 1
        e["last_s"] = round(time.time() - t0, 2)
        e["pids_max"] = max(e["pids_max"], pids)
        e["mem_max"] = max(e["mem_max"], num(d + "/memory.current") or 0)
        for k in ("pids.peak", "memory.peak", "memory.max", "pids.max"):
            v = num(d + "/" + k)
            if v is not None:
                e[k] = v
    time.sleep(0.05)
print(json.dumps({k[:12]: v for k, v in seen.items()}, indent=1))
