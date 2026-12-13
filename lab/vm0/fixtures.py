"""Synthetic VM-0a observations for tests and the offline runner.

Every value here is invented. Hashes are SHA-256 of labelled synthetic
strings, not of real gVisor files; frames are hand-encoded in the subset of
the release-20261207.4 format that lab.vm0.wire decodes. Nothing is read
from or written to the host. Builders return fresh objects on every call.
"""
import copy
import hashlib

from lab.vm0.evidence import profile
from lab.vm0.startup import expected_session
from lab.vm0.strict import digest, window_digest
from lab.vm0.wire import HEADER

RELEASE = "release-20261207.4"
COMMIT = "45c1d7d9be43d6c6f93656c5abe3b507d6073f59"
VERSION_TEXT = f"runsc version {RELEASE}\nspec: 1.1.0\n"     # synthetic spec value
ATTEMPT = "a0001"
NONCE = "1" * 64
VM_ID = "0f8e9d10-2b3c-4d5e-8f60-718293a4b5c6"
OTHER_ID = "5a5a5a5a-1111-4222-8333-944455556666"
HOST_KEY = "SHA256:" + "A" * 43
INET, MGMT = "52:54:00:00:00:01", "52:54:00:00:00:02"
OPENAT, CLOSE = 257, 3
O_RDONLY, O_WRONLY = 0, 1
CASES = {"idle": {"cid": "c" * 64, "epoch": 1}, "erofs": {"cid": "e" * 64, "epoch": 2}}


def sha(label):
    return hashlib.sha256(f"synthetic:{label}".encode()).hexdigest()


# Protobuf subset ---------------------------------------------------------

def varint(value):
    value &= (1 << 64) - 1
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(out) + bytes([value])


def field(number, value):
    if type(value) is int:
        return varint(number << 3) + varint(value)
    return varint(number << 3 | 2) + varint(len(value)) + value


def context(cid, thread=1, start=99, time_ns=1000):
    return (field(1, time_ns) + field(2, thread) + field(3, start)
            + field(6, cid.encode()))


def container_start(cid, args=(b"/canary",), cwd=b"/", env=(b"PATH=/",)):
    body = field(1, field(1, 1000) + field(6, cid.encode())) + field(2, cid.encode())
    body += field(3, cwd) + b"".join(field(4, a) for a in args) + b"".join(field(5, e) for e in env)
    return HEADER.pack(8, 1, 0) + body


def syscall(kind, cid, number, fd, phase, result=0, errno=0, pathname=None, flags=None,
            fd_path=None, thread=1, start=99, time_ns=1000, dropped=0):
    body = field(1, context(cid, thread, start, time_ns))
    if phase == "exit":
        body += field(2, field(1, result) + field(2, errno))
    body += field(3, number) + field(4, fd)
    if fd_path is not None:
        body += field(5, fd_path)
    if kind == 7:
        body += field(6, pathname if pathname is not None else b"/ro/canary")
        body += field(7, flags if flags is not None else O_RDONLY)
    return HEADER.pack(8, kind, dropped) + body


def canary_frames(case, cid=None, *, thread=1, start=99, denied_result=-1, fd_path=None,
                  args=None, env=(b"PATH=/",)):
    """The fixed canary pattern: marker, optional denied open, marker."""
    cid = cid or CASES[case]["cid"]
    args = (b"/canary", case.encode()) if args is None else args
    clock = iter(range(2000, 3000, 10))
    out = [container_start(cid, args=args, env=env)]

    def op(kind, number, fd, result=0, errno=0, flags=None):
        for phase in ("enter", "exit"):
            out.append(syscall(kind, cid, number, fd, phase, result, errno, flags=flags,
                               fd_path=fd_path, thread=thread, start=start, time_ns=next(clock)))

    def marker():
        op(7, OPENAT, -100, result=3, flags=O_RDONLY)
        op(8, CLOSE, 3)
    marker()
    if case == "erofs":
        op(7, OPENAT, -100, result=denied_result, errno=30, flags=O_WRONLY)
    marker()
    return out


def window(raw, ref):
    return {"ref": ref, "sha256": window_digest(raw), "frames": len(raw),
            "bytes": sum(map(len, raw))}


# Distribution and preflight ---------------------------------------------

MEMBERS = (("runsc", "runsc"), ("gvisor-bin/gvisor_sentry", "sentry"),
           ("gvisor-bin/gvisor-sentry-prewarmer", "prewarmer"),
           ("gvisor-bin/runsc-fd-parking", "sidecar"))


def approval():
    return {"schema": "vm0a-approval/1", "approval_id": "appr-0001", "release_ref": RELEASE,
            "source_commit": COMMIT, "arch": "x86_64",
            "archive": {"name": "gvisor.tar.zstd", "sha512": hashlib.sha512(b"synthetic:archive").hexdigest()},
            "publishers": ["gvisor"],
            "channels": [{"publisher": "gvisor", "channel": "gcs-bucket"},
                         {"publisher": "gvisor", "channel": "github-release-mirror"}],
            "members": [{"path": p, "role": r, "type": "file", "mode": "0755",
                         "size": 1000 + i, "sha256": sha(p)} for i, (p, r) in enumerate(MEMBERS)]}


def manifest():
    a = approval()
    return {"schema": "vm0a-manifest/1", "release_ref": RELEASE, "source_commit": COMMIT,
            "arch": "x86_64", "archive": dict(a["archive"]),
            "channel": {"publisher": "gvisor", "channel": "gcs-bucket"},
            "members": [{"path": m["path"], "type": "file", "mode": m["mode"], "size": m["size"],
                         "sha256": m["sha256"], "nlink": 1} for m in a["members"]],
            "measured_by": "controller"}


def metadata_text(drop=None):
    """trace metadata output for the 11-point x86-64 raw profile."""
    points = profile("amd64")
    lines = [f"POINTS ({len(points) - (1 if drop else 0)})"]
    for name, (opt, ctx) in points.items():
        if name != drop:
            lines.append(f"Name: {name}, optional fields: [{'|'.join(opt)}], "
                         f"context fields: [{'|'.join(ctx)}]")
    return "\n".join(lines + ["", "SINKS (1)", "Name: remote"])


# Startup, cut and case ----------------------------------------------------

def endpoint(case):
    return f"/run/vm0a/{ATTEMPT}-{case}/sink"


def startup(case):
    c = CASES[case]
    return {"source": "controller",
            "invocation": {"env": ["PATH"],
                           "flags": ["--network=none", "--sidecar-release-enforcement-policy=ALWAYS",
                                     "--pod-init-config"]},
            "session": expected_session(endpoint(case)),
            "create": {"rc": 0},
            "state": {"id": c["cid"], "status": "created"},
            "version_text": VERSION_TEXT,
            "listener": {"endpoint": endpoint(case), "bound_by": "controller", "connections": 1,
                         "handshake_version": 1, "epoch": c["epoch"],
                         "peer": {"uid": 0, "exe_sha256": sha("gvisor-bin/gvisor_sentry")}},
            "trace_list": {"parsed": True,
                           "sessions": [{"name": "Default", "sinks": [{"name": "remote", "dropped": 0}]}]},
            "counters": {"frames_total": 0, "dropped_oob": 0, "dropped_hdr": 0, "invalid": 0,
                         "truncated": 0},
            "workload_started": False}


def drain(total, epoch, read=None):
    conn = {"conn": 1, "epoch": epoch, "frames": total, "first_dropped": 0, "last_dropped": 0,
            "max_dropped": 0, "dropped_decreases": 0, "invalid": 0, "truncated": 0,
            "closed": False}
    return {"ok": True, "read": total if read is None else read, "eof": False,
            "frames_total": total, "conns": [conn]}


def cut(total, epoch, t0=100, rid=None):
    rid = rid or {1: CASES["idle"]["cid"], 2: CASES["erofs"]["cid"]}.get(epoch, CASES["idle"]["cid"])
    return {"source": "controller",
            "actions": [{"op": "pause", "rc": 0, "t_ns": t0, "id": rid},
                        {"op": "drain", "rc": 0, "t_ns": t0 + 10, "result": drain(total, epoch)},
                        {"op": "list", "rc": 0, "t_ns": t0 + 20, "id": rid,
                         "trace": {"parsed": True, "sessions": [
                             {"name": "Default", "sinks": [{"name": "remote", "dropped": 0}]}]}},
                        {"op": "drain", "rc": 0, "t_ns": t0 + 30, "result": drain(total, epoch, 0)},
                        {"op": "resume", "rc": 0, "t_ns": t0 + 40, "id": rid}],
            "receiver": {"events_after_pause": 0, "connections_seen": 1, "invalid_total": 0,
                         "truncated_total": 0}}


def case(name, seq, raw=None):
    raw = canary_frames(name) if raw is None else raw
    c = CASES[name]
    obs = {"seq": seq, "stage": "case", "source": "controller", "case": name,
           "case_attempt_id": f"{ATTEMPT}-{name}", "runtime_id": c["cid"],
           "source_epoch": c["epoch"], "endpoint": endpoint(name), "startup": startup(name),
           "window": window(raw, f"w-{ATTEMPT}-{name}"),
           "mount": {"source": "controller", "mountpoint": "/ro", "options": ["ro", "nosuid", "nodev"],
                     "observed": "sandbox_mountinfo"},
           "hashes": {"source": "controller", "before": sha("canary"), "after": sha("canary")},
           "cut": cut(len(raw), c["epoch"])}
    return obs, raw


# Lifecycle ---------------------------------------------------------------

def stages():
    """The ordered happy-path observations without preservation."""
    probes = lambda result: [{"family": fam, "target": "literal", "transport_rc": 0, "result": result}
                             for fam in ("ipv4", "ipv6")]
    obs = [
        {"seq": 1, "stage": "absent", "source": "host",
         "lookup": {"name": f"vm0a-{ATTEMPT}", "result": "not_found", "code": "no_such_resource"},
         "listing": {"complete": True, "names": ["vm0a-older"], "ids": [OTHER_ID]}},
        {"seq": 2, "stage": "created", "source": "host", "create": {"status": "ok", "rc": 0},
         "lookup": {"result": "found", "name": f"vm0a-{ATTEMPT}", "id": VM_ID,
                    "owner_nonce": NONCE, "host_key_fp": HOST_KEY}},
        {"seq": 3, "stage": "inventory", "source": "host", "id": VM_ID, "owner_nonce": NONCE,
         "disks": [{"key": f"pool/vm0a-{ATTEMPT}.qcow2", "role": "overlay", "owner_nonce": NONCE,
                    "backing": "base/noble-synthetic.qcow2"}],
         "base": {"key": "base/noble-synthetic.qcow2", "sha256": sha("base"), "read_only": True,
                  "owned": False},
         "nics": {"inet": INET, "mgmt": MGMT}},
        {"seq": 4, "stage": "management", "source": "controller", "id": VM_ID,
         "channel": {"kind": "ssh", "transport_rc": 0, "host_key_fp": HOST_KEY, "mac": MGMT},
         "identity": {"vm_id": VM_ID}},
        {"seq": 5, "stage": "isolation", "source": "controller", "id": VM_ID,
         "before": {"probes": probes("connected")},
         "cut": {"source": "host", "mac": INET, "rc": 0, "link": "down"},
         "after": {"management": {"transport_rc": 0, "host_key_fp": HOST_KEY, "mac": MGMT},
                   "host": {"source": "host", "mac": INET, "link": "down",
                            "paths": {"ipv4": {"forwarding": False}, "ipv6": {"forwarding": False}}},
                   "probes": probes("ENETUNREACH")}},
        {"seq": 6, "stage": "preflight", "source": "controller", "approval": approval(),
         "manifest": manifest(), "invocations": [{"purpose": "version"}, {"purpose": "metadata"}],
         "version_text": VERSION_TEXT, "metadata_text": metadata_text()},
    ]
    raw = {}
    for seq, name in ((7, "idle"), (8, "erofs")):
        o, frames = case(name, seq)
        obs.append(o)
        raw[o["case_attempt_id"]] = frames
    obs.append({"seq": 9, "stage": "collection", "source": "controller", "id": VM_ID,
                "transport_rc": 0,
                "guest_manifest": {"files": 6, "bytes": 4096, "sha256": sha("bundle")},
                "host_copy": {"bytes": 4096, "sha256": sha("bundle")}, "extracted": False})
    return obs, raw


def refs(observations):
    return [{"seq": o["seq"], "sha256": digest(o)} for o in observations]


def preservation(observations, seq=None):
    return {"seq": seq or (observations[-1]["seq"] + 1 if observations else 1),
            "stage": "preservation", "source": "controller", "refs": refs(observations),
            "vm_kept": True, "disks_kept": True, "deleted": []}


def attempt(observations=None, preserve=True, **header):
    """A full synthetic attempt and its private raw windows."""
    obs, raw = stages()
    if observations is not None:
        obs = observations
    obs = copy.deepcopy(obs)
    if preserve:
        obs.append(preservation(obs))
    out = {"schema": "vm0a-attempt/1", "attempt_id": ATTEMPT, "planned_name": f"vm0a-{ATTEMPT}",
           "owner_nonce": NONCE, "platform": "linux-x86_64", "dataset": "synthetic",
           "observations": obs}
    out.update(header)
    return out, raw
