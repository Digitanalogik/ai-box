"""Offline diagnostic only. No real sockets, guest work, downloads or infrastructure.
Rerun with python3 -IB evidence_checks.py vm0-kit-20261213.zip
Success reproduces deficiencies of that exact archive, not an acceptance decision.
"""
from pathlib import Path
import base64
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import types
import zipfile

EXPECTED = "1c673c5a646350ecca3d5649ddefa969aaeae4a0250dfd5bcdc8405b4966188c"

def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj)+"\n")

def rows(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(obj)+"\n" for obj in records))

def loadmod(root, name):
    path = root/(name+".py")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module

def cut(total=0, hdr=0, more=0):
    def drain(n):
        return dict(ok=True, read=0, eof=False, frames_total=n, conns=[dict(last_dropped=hdr,frames=n)])
    return dict(tag="cut", rc=dict(pause=0,list=0,resume=0),
                trace=dict(parsed=True,sessions=1,dropped=total,sinks=[dict(name="remote",dropped=total)]),
                drain1=drain(1),drain2=drain(1+more))

def main(root):
    a = loadmod(root,"analyze")
    s = loadmod(root,"selftest")
    r = loadmod(root,"receiver")
    out = {}
    def summary(label, cfg=None, fail=False):
        run=root/label
        run.mkdir()
        if cfg is not None:
            put(run/"env.json",cfg)
        if fail:
            (run/"s01-preflight").mkdir()
        proc = subprocess.run([sys.executable,"-IB",str(root/"analyze.py"),str(run)],capture_output=True,timeout=5)
        report = json.loads((run/"summary.json").read_bytes())
        out[label] = dict(rc=proc.returncode, hint=report["decision_hint"],
                          steps={k:v["verdict"] for k,v in report["steps"].items() if v["verdict"]!="NOT_RUN"},
                          not_run=sum(v["verdict"]=="NOT_RUN" for v in report["steps"].values()))
    summary("empty")
    summary("failed_preflight",{},True)
    summary("simulation",dict(simulated=True))
    run=root/"data"
    (run/"s02-no-listener/1").mkdir(parents=True)
    out["missing_create_result"]=a.step_no_listener(run)["verdict"]
    put(run/"s02-no-listener/1/create.json",dict(rc=2))
    (run/"s02-no-listener/1/create.err").write_text("wrong CLI option")
    out["wrong_error_cause"]=a.step_no_listener(run)["verdict"]
    out["equal_positive_counters"]=a.cut_eval(cut(7,7))
    broken=cut()
    broken["drain2"]=dict(ok=False)
    out["failed_drain"]=a.cut_eval(broken)
    out["async_frame_between_drains"]=a.cut_eval(cut(more=1))
    out["absent_rc_and_session"]=a.cut_eval(dict(trace=dict(dropped=0),drain1=dict(conns=[dict(last_dropped=0)])))
    def example(name, frames, before=None):
        path=run/name/"1"
        cx=dict(handshake=dict(version=1),peer=dict(uid=0))
        start=dict(type="CONTAINER_START",fields=dict(id=s.CID))
        rows(path/"rx/connections.jsonl",[cx])
        rows(path/"rx/frames.jsonl",[start]+frames)
        (path/"cid").write_text(s.CID)
        rows(path/"cuts.jsonl",[cut()])
        if before:
            put(path/"host-before.json",before)
        return path
    enter=dict(phase="enter",pathname="/ro/canary",flags=1,sysno=257)
    end=dict(enter,phase="exit",exit=dict(result=-1,errorno=30))
    def op(fields):
        return dict(type="SYSCALL_OPEN",fields=fields)
    idle=example("s04-s06-idle",[op(enter)])
    out["orphan_enter_as_idle"]=a.step_attempts(run,idle.parent.name,"x86_64",a.check_idle)["verdict"]
    with (idle/"rx/frames.jsonl").open("a") as f:
        f.write("incomplete\n")
    out["invalid_line_and_orphan_as_idle"]=a.step_attempts(run,idle.parent.name,"x86_64",a.check_idle)["verdict"]
    denial=example("s05-erofs",[op(enter),op(end)])
    put(denial/"wait.json",dict(exitStatus=30))
    out["missing_identity_erofs"]=a.step_attempts(run,denial.parent.name,"x86_64",a.check_erofs)["verdict"]
    ca=dict(container_id=s.CID,thread_id=1,thread_start_time_ns=11)
    cb=dict(container_id="e"*64,thread_id=1,thread_start_time_ns=12)
    out["different_containers_paired"]=a.paired_denial([dict(enter,context_data=ca),dict(end,context_data=cb)],"/ro/canary",30)
    handle=example("s08-handle",[op(dict(end,pathname="/rw/h",flags=0,exit=dict(result=3,errorno=0)))],{"/rw/h":"old"})
    out["read_only_without_close_or_after_hash"]=a.step_attempts(run,handle.parent.name,"x86_64",a.check_handle)["verdict"]
    rows(run/"s11-last-loss/1/cuts.jsonl",[cut(1,0)])
    out["step11_no_frames_no_execution_proof"]=a.step_last_loss(run,"x86_64")["verdict"]
    for key,c in [("no_frames",dict(trace=dict(dropped=0))),("loss_after_last",cut(4,0))]:
        rows(run/"s12-cut-load/1/cuts.jsonl",[dict(c,tag=str(i)) for i in range(100)])
        res=a.step_cut_load(run,"x86_64")
        out["step12_"+key]=dict(verdict=res["verdict"],detail=res["detail"],frames=res["attempts"][0]["frames"])
    sink = r.Receiver.__new__(r.Receiver)
    sink.keep_raw=True
    sink.frames_total=0
    sink.frames_file=io.StringIO()
    raw=struct.pack("<HHI",8,1,0)+s.start_msg()
    sink.record(r.Connection(1,None,{}),raw,False)
    item=json.loads(sink.frames_file.getvalue())
    out["raw_argv"]=dict(decoded_sha="args_sha256" in item["fields"],
                          canary_path_in_base64=b"/canary" in base64.b64decode(item["raw_b64"]))
    for label,field in [("only_runsc","0"*64),("nonregular","non-regular")]:
        p=root/label
        put(p,dict(files=dict(runsc=field)))
        proc=subprocess.run([sys.executable,"-IB",str(root/"tools.py"),"compare-trees",str(p),str(p)],capture_output=True,timeout=5)
        out["tree_"+label]=dict(rc=proc.returncode,tool=json.loads(proc.stdout))
    print(json.dumps(out,indent=2))
    assert out["empty"]["not_run"]==13 and "VM-1" in out["empty"]["hint"]
    assert out["step12_loss_after_last"]["verdict"]=="PASS" and out["raw_argv"]["canary_path_in_base64"]
    assert out["failed_drain"]["status"]=="clean" and out["orphan_enter_as_idle"]=="PASS"

if __name__=="__main__":
    if os.geteuid()==0:
        raise SystemExit("Use an unprivileged user on Linux")
    body=Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(body).hexdigest()!=EXPECTED:
        raise SystemExit("Use the original reviewed ZIP")
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(io.BytesIO(body)) as z:
        root=Path(d)
        for py in ["analyze.py","tools.py","selftest.py","receiver.py"]:
            (root/py).write_bytes(z.read("vm0-kit/vm0/"+py))
        main(root)
