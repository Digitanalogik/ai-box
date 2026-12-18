"""VM root: after N allowed model calls in the newest run, delete the live seccheck session."""
import glob, json, os, subprocess, sys, time
start, want = time.time(), int(sys.argv[1])
while time.time() - start < 180:
    logs = [p for p in glob.glob("/root/p21/out/benchmark-state/run-*/runs/*/control/gateway_audit.jsonl")
            if os.path.getmtime(p) >= start]
    if logs:
        allowed = sum('"decision": "allow"' in line for line in open(max(logs, key=os.path.getmtime)))
        if allowed >= want:
            for cid in subprocess.check_output(["docker", "ps", "-q", "--no-trunc", "--filter",
                                                "label=sandbox.managed=true"], text=True).split():
                r = subprocess.run(["/usr/local/bin/runsc", "--root=/run/docker/runtime-runc/moby", "trace",
                                    "delete", "--name=Default", cid], capture_output=True, text=True)
                print(json.dumps({"deleted_after_allowed": allowed, "t_s": round(time.time() - start, 3),
                                  "rc": r.returncode, "cid": cid[:12]}), flush=True)
            break
    time.sleep(0.005)
else:
    print(json.dumps({"timeout": True}))
