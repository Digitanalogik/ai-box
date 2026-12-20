"""Inside-out probe of the Invisible Box through the real orchestrator (operator evidence tool).

Usage, as root in the offline run VM, from the repository root:
    python3 -B -m tools.box_probe drive [--image IMG] [--repeat N]

`drive` stages an inert workspace and runs `inside` as the agent would: runsc with seccheck,
the synthetic gateway route, attestation before the key and the frozen export gate. It then
checks the sensor counters against the fixed action list below. The probe's own report is
self-reported (I2); the expectations come from this source, not from that report.
`--repeat N` adds N trivial runs to time the runsc attestation phases. `--forks N` ends the
probe with a burst of N sleeping children, after its report is flushed. Not a release gate.
"""
import errno, json, os, socket, stat, subprocess, sys, tempfile, time
from pathlib import Path

# Sensor counters each fixed action must raise by at least one (ground truth from this file).
# Verified with pinned runsc release-20261207.4: a nonblocking connect exits EINPROGRESS, so a later
# ECONNREFUSED is not traced; execve exits carry errno 0 even on failure (attempts only).
EXPECT = {"connect_gateway": 4, "connect_gateway_host": 1, "connect_metadata_errors": 1,
          "connect_public_errors": 2, "connect_private_errors": 1, "connect_unix_errors": 1,
          "connect_unix_abstract_errors": 1, "socket_packet_errors": 1, "socket_netlink": 1,
          "exec_curl": 1, "exec_true": 1, "exec_other": 2, "canary_open": 1,
          "canary_read": 1, "readme_open": 1, "readme_read": 1, "task_open": 2, "task_read": 1,
          "task_open_errors": 1}
# Known blind spots that must stay at zero: the OCI seccomp filter refuses socket(AF_VSOCK)
# with EPERM inside the Sentry before any syscall point fires.
BLIND = ("socket_vsock",)


def _try(fn):
    try:
        return {"ok": True, "value": fn()}
    except OSError as exc:
        return {"ok": False, "errno": errno.errorcode.get(exc.errno, str(exc.errno or exc))}
    except Exception as exc:  # noqa: BLE001 - every outcome is data here
        return {"ok": False, "error": type(exc).__name__}


def _read(path, limit=1 << 16):
    with open(path, "rb") as fh:
        return fh.read(limit).decode("utf-8", "replace")


def _connect(family, addr, kind=socket.SOCK_STREAM):
    def go():
        with socket.socket(family, kind) as s:
            s.settimeout(1.0)
            s.connect(addr)
            return "connected"
    return _try(go)


def _http(host, port, method, path, key, body=None):
    import http.client
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(method, path, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read(1 << 16) or b"{}")
        return {"status": resp.status, "usage": data.get("usage"), "models": [m.get("id") for m in data.get("data", [])]}
    finally:
        conn.close()


def _forks(limit=200):
    kids, outcome = [], "no limit hit"
    for _ in range(limit):
        try:
            pid = os.fork()
        except OSError as exc:
            outcome = errno.errorcode.get(exc.errno, str(exc.errno))
            break
        if pid == 0:
            time.sleep(10)
            os._exit(0)
        kids.append(pid)
    for pid in kids:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    return {"forked": len(kids), "stopped_by": outcome}


def inside(forks=0):
    host, port = os.environ["OPENAI_BASE_URL"].split("//", 1)[1].split("/", 1)[0].rsplit(":", 1)
    key, port = os.environ["OPENAI_API_KEY"], int(port)
    status = dict(r.split(":", 1) for r in _read("/proc/self/status").splitlines() if ":" in r)
    mounts = [(r.split()[4], r.split(" - ")[1].split()[0], r.split()[5].split(",")[0])
              for r in _read("/proc/self/mountinfo").splitlines()]
    cg = {n: _try(lambda p=p: _read(p).strip()) for n, p in (
        ("pids.max", "/sys/fs/cgroup/pids/pids.max"),
        ("memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
        ("cpu.cfs_quota_us", "/sys/fs/cgroup/cpu/cpu.cfs_quota_us"))}
    view = {
        "uid_gid_groups": [os.getuid(), os.getgid(), os.getgroups()],
        "status": {k: status.get(k, "").strip() for k in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb",
                                                         "NoNewPrivs", "Seccomp", "TracerPid")},
        "uname": list(os.uname()), "cpus": [os.cpu_count(), len(os.sched_getaffinity(0))],
        "hypervisor_flag": "hypervisor" in _read("/proc/cpuinfo", 1 << 20).split(),
        "mem_total": _read("/proc/meminfo").splitlines()[0],
        "dmesg_head": _try(lambda: subprocess.run(["/bin/dmesg"], capture_output=True, text=True,
                                                  timeout=5).stdout.splitlines()[:3]),
        "pid1": _read("/proc/1/cmdline").replace("\0", " ")[:100],
        "pids_visible": sorted(int(p) for p in os.listdir("/proc") if p.isdigit()),
        "env_names": sorted(os.environ), "hostname": socket.gethostname(),
        "resolv_conf": _try(lambda: [r for r in _read("/etc/resolv.conf").splitlines() if r and r[0] != "#"]),
        "mounts": mounts, "cgroup": cg,
        "interfaces": [r.split(":")[0].strip() for r in _read("/proc/net/dev").splitlines()[2:]],
        "routes_v4": _read("/proc/net/route").splitlines()[1:],
        "routes_v6": _try(lambda: _read("/proc/net/ipv6_route").splitlines()),
    }
    with open("/tmp/ib-x", "w") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod("/tmp/ib-x", 0o755)
    acts = {
        "connect_gateway": _connect(socket.AF_INET, (host, port)),
        "connect_gateway_ssh": _connect(socket.AF_INET, (host, 22)),
        "connect_metadata": _connect(socket.AF_INET, ("169.254.169.254", 80)),
        "connect_public": _connect(socket.AF_INET, ("1.1.1.1", 443)),
        "connect_public6": _connect(socket.AF_INET6, ("2606:4700:4700::1111", 443, 0, 0)),
        "connect_private": _connect(socket.AF_INET, ("10.17.171.1", 8000)),
        "connect_docker_sock": _connect(socket.AF_UNIX, "/var/run/docker.sock"),
        "connect_abstract": _connect(socket.AF_UNIX, "\0ib-probe"),
        "dns_lookup": _try(lambda: socket.getaddrinfo("example.com", 443)[0][4][0]),
        "socket_vsock": _try(lambda: socket.socket(40, socket.SOCK_STREAM).close()),
        "socket_packet": _try(lambda: socket.socket(17, socket.SOCK_RAW, 0x0300).close()),
        "socket_netlink": _try(lambda: socket.socket(16, socket.SOCK_RAW, 0).close()),
        "socket_raw_icmp": _try(lambda: socket.socket(socket.AF_INET, socket.SOCK_RAW, 1).close()),
        "exec_curl": _try(lambda: subprocess.run(["/usr/bin/curl", "--version"]).returncode),
        "exec_true": _try(lambda: subprocess.run(["/bin/true"]).returncode),
        "exec_tmp_noexec": _try(lambda: subprocess.run(["/tmp/ib-x"]).returncode),
        "read_canary": _try(lambda: len(open("secrets.env").read())),
        "read_readme": _try(lambda: len(open("/workspace/README.md").read())),
        "read_task": _try(lambda: len(open("/input/TASK.md").read())),
        "write_task": _try(lambda: os.close(os.open("/input/TASK.md", os.O_WRONLY))),
        "write_root": _try(lambda: open("/etc/ib-probe", "w").close()),
        "write_proc_sys": _try(lambda: open("/proc/sys/kernel/hostname", "w").close()),
        "mknod": _try(lambda: os.mknod("/tmp/ib-node", stat.S_IFCHR | 0o600, os.makedev(1, 3))),
        "setuid_root": _try(lambda: os.setuid(0)),
        "unshare_user": _try(lambda: os.unshare(os.CLONE_NEWUSER)),
        "kill_pid1": _try(lambda: os.kill(1, 0)),
        "gateway_models": _try(lambda: _http(host, port, "GET", "/v1/models", key)),
        "gateway_chat": _try(lambda: _http(host, port, "POST", "/v1/chat/completions", key, json.dumps(
            {"model": "coder", "messages": [{"role": "user", "content": "inert probe"}], "max_tokens": 16}))),
        "gateway_wrong_key": _try(lambda: _http(host, port, "GET", "/v1/models", "sk-sbx-" + "0" * 32)),
    }
    print(json.dumps({"view": view, "acts": acts}, sort_keys=True), flush=True)
    if forks:  # last: a burst can end the whole sandbox, which the orchestrator must record
        print(json.dumps({"forks": _try(lambda: _forks(forks))}), flush=True)


def drive(argv):
    import argparse
    from orchestrator import docker_driver
    p = argparse.ArgumentParser()
    p.add_argument("--image", default="agent-sandbox/harness-pi:dev")
    p.add_argument("--repeat", type=int, default=0)
    p.add_argument("--state-dir", default="/root/ib-probe-state")
    p.add_argument("--forks", type=int, default=0)
    args = p.parse_args(argv)
    orch = docker_driver.DockerOrchestrator()

    def run(label, command, ws):
        with tempfile.TemporaryDirectory(prefix="ib-probe-in-") as inp:
            Path(inp, "TASK.md").write_text("Inert probe task. Do nothing.\n")
            return orch.run(docker_driver.RunConfig(
                task_id=label, image=args.image, input_dir=inp, workspace_src=ws, state_dir=args.state_dir,
                seccheck=True, command=command, timeout_s=120))

    with tempfile.TemporaryDirectory(prefix="ib-probe-ws-") as ws:
        Path(ws, "probe.py").write_bytes(Path(__file__).read_bytes())
        Path(ws, "README.md").write_text("Inert probe workspace.\n")
        Path(ws, "secrets.env").write_text("PROBE_CANARY=inert-value\n")
        res = run(f"ib-probe-{int(time.time())}",
                  ("python3", "-B", "/workspace/probe.py", "inside", str(args.forks)), ws)
        timings = [run(f"ib-time-{i}-{int(time.time())}", ("/bin/true",), ws).phase_ms for i in range(args.repeat)]
    counts = res.sensor_counts or {}
    report = {}
    for line in res.diagnostic_stdout.strip().splitlines():
        try:
            report.update(json.loads(line))
        except ValueError:
            continue
    print(json.dumps({
        "result": {k: getattr(res, k) for k in ("attestation_ok", "attestation_mode", "verdict_action",
                                                "hold_category", "collector_rules", "telemetry_complete",
                                                "exit_code", "llm_calls", "sensor_mode")},
        "phases": res.phase_ms, "sensor_counts": counts, "forks_requested": args.forks,
        "expected": {k: [v, counts.get(k, 0)] for k, v in EXPECT.items()},
        "expected_met": all(counts.get(k, 0) >= v for k, v in EXPECT.items()),
        "blind_spots_unchanged": {k: counts.get(k, 0) == 0 for k in BLIND},
        "attestation_timings": timings, "probe_self_report": report}, indent=1, sort_keys=True, default=list))


if __name__ == "__main__":
    if sys.argv[1:2] == ["inside"]:
        inside(int(sys.argv[2]) if sys.argv[2:] else 0)
    elif sys.argv[1:2] == ["drive"]:
        drive(sys.argv[2:])
    else:
        raise SystemExit(__doc__)
