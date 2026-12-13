"""Static comparison with a local gVisor tag. No binary or runtime is used.
Usage: python3 -IB profile_check.py vm0-kit-20261213.zip /path/to/gvisor
"""
import hashlib, io, json, re, subprocess, sys, zipfile
from pathlib import Path
src = Path(sys.argv[2]).resolve()
rev = "45c1d7d9be43d6c6f93656c5abe3b507d6073f59"
def git(*args):
    return subprocess.check_output(["git","-C",str(src),"--no-replace-objects",*args],text=True)
if git("rev-parse","refs/tags/release-20261207.4^{commit}").strip()!=rev:
    raise SystemExit("Different source revision")
def read(name):
    return git("cat-file","blob",rev+":"+name)
body = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(body).hexdigest() != "1c673c5a646350ecca3d5649ddefa969aaeae4a0250dfd5bcdc8405b4966188c":
    raise SystemExit("Use the original reviewed ZIP")
with zipfile.ZipFile(io.BytesIO(body)) as z:
    template=z.read("vm0-kit/vm0/session.template.json").decode()
    tools=z.read("vm0-kit/vm0/tools.py").decode()
    program=z.read("vm0-kit/vm0/canary.c").decode()
prefix="pkg/sentry/seccheck/"
generic=read(prefix+"metadata.go")
ctx=set(re.findall(r'Name:\s+"(\w+)"',generic.split('var defaultContextFields = ')[1].split('\n}')[0]))
table=read("pkg/sentry/syscalls/linux/linux64.go")
report={"commit":rev,"runtime_verified":False,"canary_ftruncate":bool(re.search(r'\bftruncate\s*\(',program))}
for platform,arch,truncate,ftruncate in [("x86_64","amd64",76,77),("aarch64","arm64",45,46)]:
    desc=read(prefix+"metadata_"+arch+".go")
    nums=re.search('"'+platform+r'":\s*\{"TRUNCATE":\s*(\d+),\s*"FTRUNCATE":\s*(\d+)',tools)
    assert list(map(int,nums.groups()))==[truncate,ftruncate]
    assert all(re.search(r'\b'+str(n)+r':\s+syscalls\.Supported\("'+label+'"',table)
               for n,label in ((truncate,"truncate"),(ftruncate,"ftruncate")))
    assert "addRawSyscallPoint(uintptr(i))" in desc and "sysno/%d" in generic
    assert 'Name: "container/start"' in generic
    last=int(re.search(r'const lastSyscallInTable = (\d+)',desc)[1])
    cfg=json.loads(template.replace("@TRUNCATE@",str(truncate)).replace("@FTRUNCATE@",str(ftruncate)))["trace_session"]
    problems=[]
    for p in cfg["points"]:
        name=p["name"]
        optional=set()
        if name.startswith("syscall/sysno/"):
            assert int(name.split("/")[2])<=last
        elif name.startswith("syscall/"):
            sc=name.split("/")[1]
            entry=re.search(r'addSyscallPoint\(\d+, "'+sc+r'", (.*?)\)',desc,re.S)
            if not entry:
                problems.append(name)
            else:
                optional=set(re.findall(r'Name:\s+"(\w+)"',entry[1]))
        elif name!="container/start":
            problems.append(name)
        if set(p.get("optional_fields",[]))-optional or set(p["context_fields"])-ctx:
            problems.append(name)
    report[arch]=dict(requested=len(cfg["points"]),missing=problems,raw=[truncate,ftruncate],
                      named_ftruncate=bool(re.search(r'addSyscallPoint\(\d+, "ftruncate"',desc)))
report["release_mirror_files"]=[p.strip() for p in read(".github/workflows/release_mirror_lib.sh").splitlines()
                                 if p.strip().startswith("gvisor.tar.")]
print(json.dumps(report,indent=2))
