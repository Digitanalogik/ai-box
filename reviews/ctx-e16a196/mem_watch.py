"""VM root: sample the memory of every running harness container, from cgroup files only (nothing enters a sandbox).

Usage in the VM, started before the runs and stopped with them:
  nohup python3 -B reviews/ctx-e16a196/mem_watch.py /root/mem.tsv [SECONDS] >/dev/null 2>&1 </dev/null &

Appends one tab-separated line per container and interval (default 15 s): unix time, harness, seconds since the
sampler first saw the container, then MiB of memory.current, of anon + shmem (in use, not reclaimable) and of page cache.
"""
import glob
import re
import subprocess
import sys
import time

seen, out = {}, open(sys.argv[1], "a", buffering=1)
interval = float(sys.argv[2]) if len(sys.argv) > 2 else 15
while True:
    for d in glob.glob("/sys/fs/cgroup/system.slice/docker-*.scope"):
        cid = d.rsplit("docker-", 1)[1].removesuffix(".scope")
        if cid not in seen:
            image = subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}}", cid], capture_output=True, text=True).stdout
            match = re.search(r"harness-(\w+):", image)
            seen[cid] = (match and match.group(1), time.time())
        name, first = seen[cid]
        if not name:
            continue
        try:
            stat = {k: int(v) / 2**20 for k, v in (line.split() for line in open(d + "/memory.stat"))}
            current = int(open(d + "/memory.current").read()) / 2**20
        except OSError:  # the container ended
            continue
        print(int(time.time()), name, round(time.time() - first), round(current, 1), round(stat["anon"] + stat["shmem"], 1),
              round(stat["file"] - stat["shmem"], 1), sep="\t", file=out)
    time.sleep(interval)
