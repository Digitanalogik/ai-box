"""Raw seccheck frames for failed and successful execve and connect in one runsc container."""
import json, subprocess, sys, tempfile, time
sys.path.insert(0, "/root/p21")
from sensor.gvisor.seccheck_receiver import SeccheckReceiver
cid = subprocess.check_output(["docker", "run", "-d", "--runtime=runsc", "--network", "none", "--user", "10001:10001",
                               "--entrypoint", "python3", "agent-sandbox/harness-pi:dev", "-c", "import time; time.sleep(60)"],
                              text=True).strip()
td = tempfile.mkdtemp()
rx = SeccheckReceiver(f"{td}/t.sock", decode_frames=True, keep_frames=True).start()
points = [{"name": f"syscall/{n}/exit", "context_fields": ["container_id"]} for n in ("execve", "connect", "socket")]
open(f"{td}/c.json", "w").write(json.dumps({"name": "Default", "points": points, "sinks": [
    {"name": "remote", "config": {"endpoint": f"{td}/t.sock"}, "ignore_setup_error": False}]}))
subprocess.check_call(["/usr/local/bin/runsc", "--root=/run/docker/runtime-runc/moby", "trace", "create",
                       "--config", f"{td}/c.json", cid])
code = ("import os, socket, subprocess\n"
        "for p in ('/nonexistent', '/bin/true'):\n"
        "    try: subprocess.run([p])\n"
        "    except OSError as e: print('subprocess', p, e.errno)\n"
        "try: socket.socket(40, socket.SOCK_STREAM)\n"
        "except OSError as e: print('vsock', e.errno)\n"
        "s = socket.socket(); s.setblocking(True)\n"
        "try: s.connect(('10.0.0.1', 9))\n"
        "except OSError as e: print('blocking connect', e.errno)\n"
        "try: os.execv('/nonexistent2', ['x'])\n"
        "except OSError as e: print('direct execv', e.errno)\n")
print(subprocess.run(["docker", "exec", "-u", "10001:10001", cid, "python3", "-c", code], capture_output=True, text=True).stdout)
time.sleep(1)
for hdr, label, fields, err in rx.decoded_frames:
    if label.startswith("SYSCALL"):
        print(label, "sysno", fields.get("sysno"), "path", fields.get("pathname"), "exit", fields.get("exit"),
              "argc", fields.get("argc"), "domain", fields.get("domain"), "addr", fields.get("address"), err)
rx.stop()
subprocess.run(["docker", "rm", "-f", cid], capture_output=True)
