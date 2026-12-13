"""Reproduce the reviewed shell branches in an isolated PATH. No VM, network or root.
Input is restricted to the exact reviewed archive. All infrastructure commands,
including rm, are inert stubs. The script exit code only describes reproduction.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

EXPECTED = "1c673c5a646350ecca3d5649ddefa969aaeae4a0250dfd5bcdc8405b4966188c"

def put(path, code):
    path.write_text("#!/bin/bash\n" + code + "\n")
    path.chmod(0o700)

def scenario(archive, name):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        vm = root/"vm"
        stubs = root/"bin"
        for folder in (vm, stubs, root/"vm0"):
            folder.mkdir()
        for item in ["multipass-run.sh","lab-run.sh","common.sh","lab.conf","destroy.sh"]:
            (vm/item).write_bytes(archive.read("vm0-kit/vm/"+item))
        for tool in "bash date uname mkdir dirname tee mktemp cp cat awk tail".split():
            (stubs/tool).symlink_to("/usr/bin/"+tool)
        put(stubs/"rm", "exit 0")
        put(stubs/"tar", "exit 0")
        put(stubs/"python3", "echo mock-mac")
        put(stubs/"multipass", r'''
echo "multipass $*" >> "$T"
case "$1" in
 launch) [[ $SCENARIO == mp_collision ]] && exit 1 ;;
 exec) case "$*" in *curl*) exit 255 ;; *collect) exit 7 ;; esac ;;
esac
exit 0''')
        put(stubs/"virsh", r'''
shift 2
echo "virsh $*" >> "$T"
case "$1" in
 dominfo) if [[ ! -e "$HOME/once" ]]; then : > "$HOME/once"; exit 1; fi ;;
 net-dhcp-leases) echo "a b c d 192.168.150.123/24" ;;
esac
exit 0''')
        put(stubs/"ssh", r'''
echo "ssh ${!#}" >> "$T"
case "${!#}" in *curl*) exit 255 ;; *collect) exit 7 ;; esac
exit 0''')
        put(vm/"host-check.sh", '[[ $SCENARIO != lv_uncertain ]]')
        put(vm/"create.sh", '''
echo "mock-create" >> "$T"
mkdir -p "$LAB_HOME/vms/$1"
echo '{}' > "$LAB_HOME/vms/$1/vm.json"''')
        put(vm/"net.sh", 'echo "mock link UP"')
        runfile = "multipass-run.sh" if name.startswith("mp") else "lab-run.sh"
        log = root/"calls"
        proc = subprocess.run(["/bin/bash",str(vm/runfile),"--name","test-vm"],
              env=dict(PATH=str(stubs), SCENARIO=name, TMPDIR=d, HOME=d,
                       LAB_HOME=str(root/"lab"), T=str(log)),
              cwd=d, capture_output=True, timeout=7, text=True)
        calls = log.read_text().replace(d, "<TEMP>").splitlines()
        return dict(rc=proc.returncode, commands=calls,
                    delete_requested=any(x.startswith(("multipass delete", "virsh destroy", "virsh undefine")) for x in calls),
                    started_run=any(x.endswith("vm0.sh run") for x in calls),
                    declared_blocked="egress blocked" in proc.stdout)

if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Use an unprivileged user on Linux")
    body = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(body).hexdigest() != EXPECTED:
        raise SystemExit("Use the original reviewed ZIP")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        cases = {s:scenario(archive,s) for s in ("mp_collision","lv_uncertain","mp_probe255","lv_probe255")}
    print(json.dumps(cases,indent=2))
    for k,v in cases.items():
        if k.endswith("255"):
            assert v["started_run"] and v["declared_blocked"] and v["rc"] == 7
        else:
            assert v["delete_requested"] and v["rc"] == 1 and not v["started_run"]
