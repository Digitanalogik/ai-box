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


_DOCKER_RO_ETC_FILES = frozenset({
    "/etc/hostname",
    "/etc/hosts",
    "/etc/resolv.conf",
})

_DOCKER_ETC_ROOT_RX = re.compile(
    r"^(?:/[^/\s]+)*/containers/[a-f0-9]{64}/(hostname|hosts|resolv\.conf)$"
)

_OCI_REQUIRED_RO_PROC = frozenset({
    "/proc/bus",
    "/proc/fs",
    "/proc/irq",
    "/proc/sys",
    "/proc/sysrq-trigger",
})

_OCI_REQUIRED_MASKED_PROC = frozenset({
    "/proc/interrupts",
    "/proc/kcore",
    "/proc/keys",
    "/proc/timer_list",
})

_OCI_MASKED_PROC_FILES = frozenset({
    "/proc/acpi",
    "/proc/asound",
    "/proc/interrupts",
    "/proc/kcore",
    "/proc/keys",
    "/proc/latency_stats",
    "/proc/sched_debug",
    "/proc/scsi",
    "/proc/timer_list",
    "/proc/timer_stats",
})

# P0.2/CBN-02: the only :ro destinations a trusted OCI launch may present (I3).
_ALLOWED_RO_TARGETS = (
    frozenset({"/", "/input", "/sys", "/sys/fs/cgroup"})
    | _DOCKER_RO_ETC_FILES | _OCI_REQUIRED_RO_PROC | _OCI_MASKED_PROC_FILES
)

# Runtime-managed virtual filesystems: ro mounts here are kernel-generated and cannot
# smuggle host files, so the bind allowlist only gates ro mounts on real filesystems.
_VIRTUAL_RO_FS = frozenset({
    "sysfs", "proc", "tmpfs", "cgroup", "cgroup2", "devtmpfs", "devpts", "mqueue",
    "binfmt_misc", "ramfs", "tracefs", "debugfs", "securityfs", "pstore", "efivarfs",
    "configfs", "fusectl", "bpf", "hugetlbfs", "autofs",
})

_OCI_DEV_MAX_MIB = 64


def _check_tmpfs_size(options, max_mib, bad_reason, size_reason):
    sizes = [item[5:] for item in options if item.startswith("size=")]
    _require(len(sizes) == 1 and re.fullmatch("[1-9][0-9]*[kKmM]?", sizes[0]), bad_reason)
    value = sizes[0].lower()
    scale = {"k": 1024, "m": 1024**2}.get(value[-1], 1)
    _require(int(value.rstrip("km")) * scale <= max_mib * 1024**2, size_reason)


def _is_docker_ro_etc(root, target, flags):
    if flags[0] != "ro" or target not in _DOCKER_RO_ETC_FILES:
        return False
    match = _DOCKER_ETC_ROOT_RX.fullmatch(root)
    return match is not None and match.group(1) == target.rsplit("/", 1)[-1]


def _is_oci_virtual_rw(target, root, fs, source, flags, options, mode):
    flag_set = set(flags)
    if target == "/proc":
        return (
            root == "/" and fs == "proc" and source == "proc"
            and {"nosuid", "nodev", "noexec"} <= flag_set
            and not {"suid", "dev", "exec"} & flag_set
            and stat.S_ISDIR(mode)
        )
    if target == "/dev":
        if not (
            root == "/" and fs == "tmpfs" and source == "tmpfs"
            and "nosuid" in flag_set and "suid" not in flag_set
            and stat.S_ISDIR(mode)
        ):
            return False
        _check_tmpfs_size(options, _OCI_DEV_MAX_MIB, "unsafe dev", "oversized dev")
        return True
    if target == "/dev/pts":
        return (
            root == "/" and fs == "devpts" and source == "devpts"
            and {"nosuid", "noexec"} <= flag_set
            and not {"suid", "exec"} & flag_set
            and stat.S_ISDIR(mode)
        )
    if target == "/dev/mqueue":
        return (
            root == "/" and fs == "mqueue" and source == "mqueue"
            and {"nosuid", "nodev", "noexec"} <= flag_set
            and not {"suid", "dev", "exec"} & flag_set
            and stat.S_ISDIR(mode)
        )
    return False


def _is_oci_devnull_mask(target, root, fs, source, dev_id, dev_fs_id, flags, mode):
    flag_set = set(flags)
    return (
        target in _OCI_MASKED_PROC_FILES
        and root == "/null"
        and fs == "tmpfs"
        and source == "tmpfs"
        and dev_fs_id is not None
        and dev_id == dev_fs_id
        and "nosuid" in flag_set
        and "suid" not in flag_set
        and stat.S_ISCHR(mode)
    )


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
        dev_id = fields[2]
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
            _require(not re.search(r"(?:docker|containerd)\.sock(?:/|$)", path), "sensitive mount")
        for path in (root, source):
            _require(not re.match(r"^/(?:etc|(?:var/)?run)(?:/|$)", path), "sensitive mount")
        if re.match(r"^/(?:etc|(?:var/)?run)(?:/|$)", target):
            _require(_is_docker_ro_etc(root, target, flags), "sensitive mount")
        if flags[0] == "rw":
            for path in (root, source):
                _require(not re.match(r"^/(?:proc|sys)(?:/|$)", path), "writable system mount")
            _require(not re.match(r"^/dev(?:/|$)", root), "writable system mount")
            if re.match(r"^/(?:proc|sys|dev)(?:/|$)", target):
                allowed_sys_target = (
                    target in {"/proc", "/dev", "/dev/pts", "/dev/mqueue"}
                    or (target in _OCI_MASKED_PROC_FILES and root == "/null")
                )
                _require(allowed_sys_target, "writable system mount")
        yield target, fs, flags, superflags, dev_id, root, source
    _require("/" in seen, "missing root")


def _check_mounts(s, spec):
    parsed = list(_mounts(s.mountinfo))
    dev_fs_id = None
    proc_fs_id = None
    for path, fs, flags, options, dev_id, root, source in parsed:
        if path == "/dev" and root == "/" and fs == "tmpfs" and source == "tmpfs":
            dev_fs_id = dev_id
        elif path == "/proc" and root == "/" and fs == "proc" and source == "proc":
            proc_fs_id = dev_id

    proc_rw = False
    seen_ro_proc = set()
    seen_masked_proc = set()

    for path, fs, flags, options, dev_id, root, source in parsed:
        mode = s.modes[path]
        _require(not stat.S_ISSOCK(mode), "socket mount")
        if _is_oci_devnull_mask(path, root, fs, source, dev_id, dev_fs_id, flags, mode):
            seen_masked_proc.add(path)
            continue
        _require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "special mount")
        if path in _DOCKER_RO_ETC_FILES:
            _require(flags[0] == "ro" and stat.S_ISREG(mode), "sensitive mount")
            continue
        if flags[0] == "ro":
            flag_set = set(flags)
            if (path in _OCI_REQUIRED_RO_PROC and fs == "proc" and source == "proc"
                    and root == path[len("/proc"):]
                    and (proc_fs_id is None or dev_id == proc_fs_id)
                    and {"nosuid", "nodev", "noexec"} <= flag_set
                    and not {"suid", "dev", "exec"} & flag_set):
                seen_ro_proc.add(path)
            elif path in _OCI_MASKED_PROC_FILES and fs == "tmpfs" and source == "tmpfs":
                seen_masked_proc.add(path)
            else:
                _require(fs in _VIRTUAL_RO_FS or path in _ALLOWED_RO_TARGETS,
                         f"unexpected readonly mount at {path}")
            continue
        if _is_oci_virtual_rw(path, root, fs, source, flags, options, mode):
            if path == "/proc":
                proc_rw = True
            continue
        _require(path in spec.writable and stat.S_ISDIR(mode), "unexpected writable mount")
        if path == "/tmp":
            _require(fs == "tmpfs" and {"noexec", "nosuid", "nodev"} <= set(flags)
                     and not {"exec", "suid", "dev"}.intersection(flags),
                     "unsafe tmp")
            _check_tmpfs_size(options, spec.tmp_mib, "unsafe tmp", "oversized tmp")

    if proc_rw:
        _require(_OCI_REQUIRED_RO_PROC <= seen_ro_proc, "incomplete proc readonly masks")
        _require(_OCI_REQUIRED_MASKED_PROC <= seen_masked_proc, "incomplete proc masked paths")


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


def attest_runsc(raw, spec, info, expected, state):
    """Match the external static probe of virtual PID 1 to the paused Sentry."""
    try:
        cid, cfg = info["Id"], info["HostConfig"]
        _require(state["status"] == "paused" and state["id"] == cid
                 and state["pid"] == info["State"]["Pid"] > 0, "Sentry binding")
        _require(cfg["Runtime"] == "runsc" and not cfg["Privileged"] and cfg["ReadonlyRootfs"]
                 and cfg["CapDrop"] == ["ALL"] and "no-new-privileges:true" in cfg["SecurityOpt"]
                 and cfg["Tmpfs"] == {"/tmp": f"rw,noexec,nosuid,nodev,size={spec.tmp_mib}m"}
                 and _OCI_REQUIRED_RO_PROC <= set(cfg["ReadonlyPaths"])
                 and _OCI_REQUIRED_MASKED_PROC <= set(cfg["MaskedPaths"]), "runsc hardening")
        _require(len(info["Mounts"]) == 2 and
                 {(m["Type"], m["Destination"], m["Source"], m["RW"]) for m in info["Mounts"]}
                 == {("bind", k, str(v), k == "/workspace") for k, v in expected.items()}, "runsc binds")
        status, mounts, v4, v6, dev, end = raw.decode().split("\0")
        _require(not end, "invalid probe")
        s = ProcSnapshot(mounts, status, v4, v6, dev, {})
        _status(s, spec)
        _network(s, spec)
        # Exact layout observed with the pinned Sentry. /proc is emulated.
        # The static witness also checks protected paths as the workload UID.
        allowed = {"/": ("9p","ro"), "/input": ("9p","ro"), "/workspace": ("9p","rw"),
                   "/dev": ("dev","rw"), "/dev/pts": ("devpts","rw"), "/proc": ("proc","rw"),
                   "/sys": ("sysfs","ro"), "/sys/fs/cgroup": ("tmpfs","ro"), "/tmp": ("tmpfs","rw")}
        allowed.update({name: ("9p","ro") for name in _DOCKER_RO_ETC_FILES})
        for row in mounts.splitlines():
            cols = row.split()
            root, dest, flags = cols[3:6]
            fs, source, options = cols[-3:]
            flags = flags.split(",")
            _require(cols[-4] == "-" and source == "none", "mount source")
            if fs == "cgroup" and root == "/" + cid and re.fullmatch(
                    r"/sys/fs/cgroup/(cpu|cpuacct|cpuset|devices|job|memory|pids)", dest):
                continue
            _require(root == "/" and allowed.pop(dest, None) == (fs, flags[0])
                     and not {"ro","rw"}.intersection(flags[1:]), "unexpected runsc mount")
            if dest == "/tmp":
                _require({"nosuid","noexec"} <= set(flags), "unsafe tmp")
                _check_tmpfs_size(options.split(","), spec.tmp_mib, "unsafe tmp", "oversized tmp")
        _require(not allowed, "missing runsc mounts")
        return AttestationResult(True, (), hashlib.sha256(raw + cid.encode()).hexdigest())
    except (KeyError, ValueError, IndexError, TypeError) as exc:
        return AttestationResult(False, (str(exc) if isinstance(exc, ValueError) else "missing evidence",), "")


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
        if stat.S_ISCHR(info.st_mode):
            _require((os.major(info.st_rdev), os.minor(info.st_rdev)) == (1, 3),
                     "unsafe char device")
        return info.st_mode


def attest_pid(pid: int, spec: AttestationSpec, *, mode_resolver=None) -> AttestationResult:
    try:
        _require(type(pid) is int and pid > 0, "invalid PID")
        with ExitStack() as stack:
            proc = _open(stack, None, "/proc")
            directory = _open(stack, proc, str(pid))
            start = _start(directory, pid)
            net = _open(stack, directory, "net")
            mounts = _read(directory, "mountinfo")
            try:
                parsed = list(_mounts(mounts))
            except ValueError:
                parsed = None
            modes = {}
            if parsed is not None:
                try:
                    # Only follow the kernel's root magic link on the pinned proc PID.
                    root = _open(stack, directory, "root", os.O_PATH | os.O_DIRECTORY)
                    modes = {entry[0]: _mode(root, entry[0]) for entry in parsed}
                except PermissionError:
                    if mode_resolver is None:
                        raise
                    modes = mode_resolver(parsed)
                    _require(type(modes) is dict and all(
                        type(k) is str and type(v) is int for k, v in modes.items()
                    ), "invalid external modes")
            snapshot = ProcSnapshot(mounts, _read(directory, "status"), _read(net, "route"),
                                    _read(net, "ipv6_route"), _read(net, "dev"), modes, start)
            current = _open(stack, proc, str(pid))
            _require(os.path.samestat(os.fstat(directory), os.fstat(current))
                     and start == _start(directory, pid) == _start(current, pid), "PID changed")
            return attest_snapshot(snapshot, spec)
    except (OSError, ValueError, IndexError):
        return AttestationResult(False, ("unavailable or unstable proc evidence",), "")
