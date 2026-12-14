"""External evidence for a trusted launcher holding the target and writers frozen.

Keep the launch gate closed through inspection. Bind expected_starttime to the
launch record when available. A successful snapshot is point-in-time evidence.
"""
from contextlib import ExitStack
from dataclasses import asdict, dataclass
import hashlib
import json
import os
import re
import stat


@dataclass(frozen=True)
class AttestationSpec:
    uid: int = 10001
    gid: int = 10001
    writable: tuple[str, ...] = ("/workspace", "/tmp")
    veth: str = "eth0"
    tmp_mib: int = 64
    expected_starttime: int | None = None

    def __post_init__(self):
        if not (type(self.uid) is int and 0 < self.uid < 2**32 - 1
                and type(self.gid) is int and 0 < self.gid < 2**32 - 1
                and type(self.writable) is tuple
                and len(set(self.writable)) == len(self.writable)
                and set(self.writable) <= {"/workspace", "/tmp"}
                and re.fullmatch(r"eth[0-9]{1,12}", self.veth)
                and type(self.tmp_mib) is int and 0 < self.tmp_mib <= 64
                and (self.expected_starttime is None or
                     type(self.expected_starttime) is int and self.expected_starttime > 0)):
            raise ValueError("invalid isolation spec")


@dataclass(frozen=True)
class ProcSnapshot:
    mountinfo: str
    status: str
    route: str
    ipv6_route: str
    dev: str
    modes: dict[str, int]
    starttime: int = 0


@dataclass(frozen=True)
class AttestationResult:
    ok: bool
    violations: tuple[str, ...]
    digest: str


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _path(raw):
    _require(re.fullmatch(r"/(?:[^\\\s\x00]|\\(?:040|011|012|134))*", raw),
             "invalid mount escape")
    path = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), raw)
    _require(path == "/" or all(p not in ("", ".", "..") for p in path.split("/")[1:]),
             "ambiguous path")
    return path


def _mounts(raw):
    seen = set()
    ids = set()
    for line in raw.removesuffix("\n").split("\n"):
        fields = line.split(" ")
        _require(len(fields) >= 10 and all(fields) and fields[-4] == "-"
                 and all(re.fullmatch(r"(?:shared|master|propagate_from):[0-9]+|unbindable", tag)
                         for tag in fields[6:-4])
                 and all(not re.search(r"[\s\x00]", field) for field in fields)
                 and re.fullmatch(r"[1-9][0-9]* [0-9]+ [0-9]+:[0-9]+", " ".join(fields[:3]))
                 and fields[0] not in ids, "invalid mountinfo")
        ids.add(fields[0])
        root, target = map(_path, fields[3:5])
        fs, source, options = fields[-3:]
        if source.startswith("/"):
            source = _path(source)
        flags = fields[5].split(",")
        superflags = options.split(",")
        for group in (flags, superflags):
            _require(all(group) and group[0] in ("ro", "rw")
                     and not {"ro", "rw"}.intersection(group[1:]), "invalid mount flags")
        _require(target not in seen, "stacked mount")
        seen.add(target)
        for path in (root, target, source):
            _require(not re.match(r"^/(?:etc|(?:var/)?run)(?:/|$)", path)
                     and not re.search(r"(?:docker|containerd)\.sock(?:/|$)", path),
                     "sensitive mount")
            if flags[0] == "rw":
                _require(not re.match(r"^/(?:proc|sys|dev)(?:/|$)", path), "writable system mount")
        yield target, fs, flags, superflags
    _require("/" in seen, "missing root")


def _check_mounts(s, spec):
    for path, fs, flags, options in _mounts(s.mountinfo):
        mode = s.modes[path]
        _require(not stat.S_ISSOCK(mode), "socket mount")
        _require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "special mount")
        if flags[0] == "ro":
            continue
        _require(path in spec.writable and stat.S_ISDIR(mode), "unexpected writable mount")
        if path == "/tmp":
            sizes = [item[5:] for item in options if item.startswith("size=")]
            _require(fs == "tmpfs" and {"noexec", "nosuid", "nodev"} <= set(flags)
                     and not {"exec", "suid", "dev"}.intersection(flags)
                     and len(sizes) == 1 and re.fullmatch("[1-9][0-9]*[kKmM]?", sizes[0]),
                     "unsafe tmp")
            value = sizes[0].lower()
            scale = {"k": 1024, "m": 1024**2}.get(value[-1], 1)
            _require(int(value.rstrip("km")) * scale <= spec.tmp_mib * 1024**2,
                     "oversized tmp")


def _status(s, spec):
    fields = {}
    for line in s.status.splitlines():
        key, sep, value = line.partition(":")
        _require(sep and key not in fields, "invalid status")
        fields[key] = value.strip()
    _require(fields["Uid"].split() == [str(spec.uid)] * 4, "uid mismatch")
    _require(fields["Gid"].split() == [str(spec.gid)] * 4, "gid mismatch")
    for group in fields.get("Groups", "").split():
        _require(group.isdecimal() and 0 < int(group) < 2**32 - 1, "unsafe group")
    for key in ("CapEff", "CapPrm", "CapInh", "CapAmb"):
        _require(re.fullmatch("0+", fields[key]), key)
    _require(fields["NoNewPrivs"] == "1", "NoNewPrivs")
    _require(fields["Seccomp"] == "2", "Seccomp")
    _require(spec.expected_starttime is None or spec.expected_starttime == s.starttime,
             "PID mismatch")


RTF_UP, RTF_GATEWAY, RTF_REJECT = 0x1, 0x2, 0x200


def _active(flags):
    return flags & RTF_UP and not flags & RTF_REJECT


def _network(s, spec):
    first, second, *rows = s.dev.splitlines()
    _require(first.startswith("Inter-") and second.strip().startswith("face"), "dev header")
    interfaces = set()
    for row in rows:
        name, _, data = row.strip().partition(":")
        _require(name in {"lo", spec.veth} - interfaces and len(data.split()) == 16
                 and all(n.isdecimal() for n in data.split()), "invalid interface")
        interfaces.add(name)
    _require("lo" in interfaces, "missing loopback")
    header, *rows = s.route.splitlines()
    _require(header.split() == "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT".split(),
             "route header")
    for row in rows:
        f = row.split()
        _require(len(f) == 11 and f[0] in interfaces
                 and all(re.fullmatch("[a-fA-F0-9]{8}", f[i]) for i in (1, 2, 7))
                 and re.fullmatch("[a-fA-F0-9]{4,8}", f[3])
                 and all(f[i].isdecimal() for i in (4, 5, 6, 8, 9, 10)), "invalid IPv4")
        flags = int(f[3], 16)
        if _active(flags):
            _require(not flags & RTF_GATEWAY and int(f[2], 16) == 0, "IPv4 gateway")
            _require(int(f[1], 16) and int(f[7], 16), "IPv4 default")
    for row in s.ipv6_route.splitlines():
        f = row.split()
        widths = (32, 2, 32, 2, 32, 8, 8, 8, 8)
        _require(len(f) == 10 and f[-1] in interfaces
                 and all(len(v) == w and re.fullmatch("[a-fA-F0-9]+", v)
                         for v, w in zip(f, widths))
                 and max(int(f[i], 16) for i in (1, 3)) <= 128, "invalid IPv6")
        flags = int(f[8], 16)
        if _active(flags):
            _require(not flags & RTF_GATEWAY and int(f[4], 16) == 0, "IPv6 gateway")
            # No internal link needs a default or a /1 through /3 aggregate.
            _require(int(f[1], 16) > 3, "IPv6 default or broad prefix")


def attest_snapshot(snapshot: ProcSnapshot, spec: AttestationSpec) -> AttestationResult:
    errors = []
    for check in (_check_mounts, _status, _network):
        try:
            check(snapshot, spec)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            errors.append(str(exc) if isinstance(exc, ValueError) else "missing evidence")
    raw = json.dumps([asdict(snapshot), asdict(spec)], sort_keys=True, separators=(",", ":"))
    return AttestationResult(not errors, tuple(errors), hashlib.sha256(raw.encode()).hexdigest())


_DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def _open(stack, parent, name, flags=_DIR):
    fd = os.open(name, flags | os.O_CLOEXEC, dir_fd=parent)
    stack.callback(os.close, fd)
    return fd


def _read(parent, name):
    with ExitStack() as stack:
        fd = _open(stack, parent, name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "invalid proc file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(2**22 + 1)
        _require(len(raw) <= 2**22, "oversized evidence")
        return raw.decode()


def _start(directory, pid):
    raw = _read(directory, "stat")
    _require(raw.startswith(f"{pid} ("), "wrong PID")
    return int(raw.rsplit(") ", 1)[1].split()[19])


def _mode(root, path):
    with ExitStack() as stack:
        fd = root
        for part in path.split("/")[1:] if path != "/" else ():
            fd = _open(stack, fd, part, os.O_PATH | os.O_NOFOLLOW)
        info = os.fstat(fd)
        _require(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, "linked mount")
        return info.st_mode


def attest_pid(pid: int, spec: AttestationSpec) -> AttestationResult:
    try:
        _require(type(pid) is int and pid > 0, "invalid PID")
        with ExitStack() as stack:
            proc = _open(stack, None, "/proc")
            directory = _open(stack, proc, str(pid))
            start = _start(directory, pid)
            net = _open(stack, directory, "net")
            # Only follow the kernel's root magic link on the pinned proc PID.
            root = _open(stack, directory, "root", os.O_PATH | os.O_DIRECTORY)
            mounts = _read(directory, "mountinfo")
            modes = {path: _mode(root, path) for path, *_ in _mounts(mounts)}
            snapshot = ProcSnapshot(mounts, _read(directory, "status"), _read(net, "route"),
                                    _read(net, "ipv6_route"), _read(net, "dev"), modes, start)
            current = _open(stack, proc, str(pid))
            _require(os.path.samestat(os.fstat(directory), os.fstat(current))
                     and start == _start(directory, pid) == _start(current, pid), "PID changed")
            return attest_snapshot(snapshot, spec)
    except (OSError, ValueError, IndexError):
        return AttestationResult(False, ("unavailable or unstable proc evidence",), "")
