from dataclasses import replace
import os
from pathlib import Path
import socket
import stat
import tempfile
import unittest
from unittest.mock import patch

from orchestrator import attest

SPEC = attest.AttestationSpec()
ROOT = "1 0 0:1 / / ro - overlay overlay rw\n"
TMP = "2 1 0:2 / /tmp rw,nodev,nosuid,noexec - tmpfs tmpfs rw,size=65536k\n"
STATUS = ("Uid: 10001 10001 10001 10001\nGid: 10001 10001 10001 10001\nGroups: 10001\nCapEff: 0\nCapPrm: 0\nCapInh: 0\n"
          "CapAmb: 0\nNoNewPrivs: 1\nSeccomp: 2\n")
HEADER = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
DEV = "Inter-| Receive | Transmit\n face |bytes\nlo:" + " 0" * 16 + "\n"
V6 = ("0" * 32 + " 00 ") * 2 + "0" * 32 + " 00000000" * 3 + " 00000001 lo\n"
GOOD = attest.ProcSnapshot(ROOT + TMP, STATUS, HEADER, "", DEV,
                           {"/": stat.S_IFDIR, "/tmp": stat.S_IFDIR})


class Attest(unittest.TestCase):
    def reject(self, **changes):
        result = attest.attest_snapshot(replace(GOOD, **changes), SPEC)
        self.assertFalse(result.ok)
        self.assertTrue(result.violations)

    def test_mounts(self):
        self.assertTrue(attest.attest_snapshot(GOOD, SPEC).ok)
        for path in ("/proc/fake", "/proc/sysrq-trigger", "/extra", "/sys/fs/cgroup"):
            self.reject(mountinfo=ROOT + TMP.replace("/tmp", path),
                        modes={**GOOD.modes, path: stat.S_IFDIR})
        for line in ("bad", TMP.replace("65536", "65537"), TMP.replace("noexec", "exec"),
                     TMP.replace("/tmp", r"/bad\123"), TMP.replace("rw,", "ro,rw,")):
            self.reject(mountinfo=ROOT + line)
        self.reject(mountinfo=ROOT.replace(" ro ", " rw "))

    def test_sensitive_bind_paths(self):
        for path in ("/run", "/var/run", "/run/user/1000", "/run/user/1000/docker.sock",
                     "/etc", "/opt/docker.sock", "/opt/containerd.sock", "/var/run/app"):
            for field in (3, 4, 8):
                row = "3 1 0:3 / /input ro - ext4 x rw".split()
                row[field] = path
                with self.subTest(path=path, field=field):
                    self.reject(mountinfo=ROOT + " ".join(row),
                                modes={**GOOD.modes, row[4]: stat.S_IFDIR})

    def test_escaped_socket(self):
        # P0.2: escapes still decode strictly; :ro mounts outside the allowlist fail closed.
        self.assertEqual(attest._path(r"/workspace/in\040put"), "/workspace/in put")
        self.reject(mountinfo=ROOT + r"3 1 0:3 / /workspace/in\040put ro - ext4 /dev/x rw",
                    modes={**GOOD.modes, "/workspace/in put": stat.S_IFREG})
        self.reject(mountinfo=ROOT + "3 1 0:3 / /input ro - ext4 /dev/x rw",
                    modes={**GOOD.modes, "/input": stat.S_IFSOCK})

    def test_readonly_mount_allowlist(self):
        # P0.2/CBN-02 gate: :ro host binds (e.g. ~/.ssh smuggling) fail closed pre-key.
        for path in ("/mnt/host_ssh", "/opt/keys", "/srv/drop"):
            with self.subTest(path=path):
                self.reject(mountinfo=ROOT + f"3 1 0:3 / {path} ro - ext4 /dev/x rw",
                            modes={**GOOD.modes, path: stat.S_IFREG})

    def test_status(self):
        for key in ("CapEff", "CapPrm", "CapInh", "CapAmb"):
            self.reject(status=STATUS.replace(key + ": 0", key + ": 1"))
        self.reject(status=STATUS.replace("10001", "0", 1))
        self.reject(status=STATUS.replace("Seccomp: 2", ""))
        self.reject(status=STATUS.replace("Privs: 1", "Privs: 0"))

    def test_groups(self):
        for gid in ("0 0 0 0", "10001 10001 0 10001", "1 1 1 1"):
            self.reject(status=STATUS.replace("Gid: 10001 10001 10001 10001", "Gid: " + gid))
        self.reject(status=STATUS.replace("Gid:", "Other:"))
        self.reject(status=STATUS.replace("Groups: 10001", "Groups: 10001 0"))
        with self.assertRaises(ValueError):
            replace(SPEC, gid=0)

    def test_indirect_routes(self):
        v4 = HEADER + "lo 01010101 00000000 0001 0 0 0 FFFFFFFF 0 0 0"
        self.assertTrue(attest.attest_snapshot(replace(GOOD, route=v4), SPEC).ok)
        self.reject(route=v4.replace("0001 ", "0003 "))
        self.reject(route=v4.replace("00000000", "0100000A"))
        self.reject(route=v4.replace("FFFFFFFF", "00000000"))
        self.reject(route=v4.replace("01010101", "00000000"))
        for dest, prefix in (("0", "01"), ("8", "01"), ("2", "03"), ("2", "00")):
            self.reject(ipv6_route=dest.ljust(32, "0") + " " + prefix + V6[35:])
        f = V6.split()
        f[0], f[1] = "fe8".ljust(32, "0"), "40"
        self.assertTrue(attest.attest_snapshot(replace(GOOD, ipv6_route=" ".join(f)), SPEC).ok)
        self.reject(ipv6_route=" ".join(f).replace("00000001 lo", "00000003 lo"))
        f[4] = "1".zfill(32)
        self.reject(ipv6_route=" ".join(f))
        f[8] = "00000203"
        self.assertTrue(attest.attest_snapshot(replace(GOOD, ipv6_route=" ".join(f)), SPEC).ok)

    def test_routes(self):
        self.reject(route=HEADER + "lo 00000000 00000000 0001 0 0 0 00000000 0 0 0")
        self.reject(ipv6_route=V6)
        self.reject(dev=DEV + "eth1:" + " 0" * 16)
        self.assertTrue(attest.attest_snapshot(replace(GOOD, ipv6_route=V6.replace(
            "00000001 lo", "00200200 lo")), SPEC).ok)

    def test_pinned_reads(self):
        original = attest._open
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as sock:
            base = Path(tmp) / "42"
            (base / "net").mkdir(parents=True)
            (base / "root/tmp").mkdir(parents=True)
            for name, value in {"mountinfo": ROOT + TMP, "status": STATUS, "net/dev": DEV,
                                "net/route": HEADER, "net/ipv6_route": "",
                                "stat": "42 (a ) b) S " + "0 " * 18 + "51"}.items():
                (base / name).write_text(value)

            def fixture(stack, parent, name, flags=attest._DIR):
                return original(stack, parent, tmp if name == "/proc" else name, flags)

            with patch.object(attest, "_open", fixture):
                self.assertTrue(attest.attest_pid(42, SPEC).ok)
                with patch.object(attest, "_start", side_effect=[51, 52]):
                    self.assertFalse(attest.attest_pid(42, SPEC).ok)
                sock.bind(os.fspath(base / "root/input"))
                (base / "mountinfo").write_text(ROOT + "3 1 0:3 / /input ro - ext4 x rw")
                self.assertFalse(attest.attest_pid(42, SPEC).ok)
                (base / "mountinfo").write_text(ROOT)
                route = base / "net/ipv6_route"
                route.unlink()
                self.assertFalse(attest.attest_pid(42, SPEC).ok)
                (base / "empty").touch()
                route.symlink_to(base / "empty")
                self.assertFalse(attest.attest_pid(42, SPEC).ok)

    def test_att5_live_docker_oci_mounts(self):
        cid = "a" * 64
        oci_lines = [
            "1 0 0:1 / / ro,relatime - overlay overlay rw",
            "2 1 0:127 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw",
            "3 1 0:138 / /dev rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
            "4 3 0:139 / /dev/pts rw,nosuid,noexec,relatime - devpts devpts rw,gid=5,mode=620",
            "5 1 0:140 / /sys ro,nosuid,nodev,noexec,relatime - sysfs sysfs ro",
            "6 5 0:30 /system.slice/docker-x.scope /sys/fs/cgroup ro,nosuid,nodev,noexec - cgroup2 cgroup rw",
            "7 3 0:122 / /dev/mqueue rw,nosuid,nodev,noexec,relatime - mqueue mqueue rw",
            "8 1 259:2 /srv/runs/r1/input /input ro,nosuid,nodev - ext4 /dev/nvme0n1p2 rw",
            "9 1 0:141 / /tmp rw,nosuid,nodev,noexec,relatime - tmpfs tmpfs rw,size=32768k",
            "10 1 259:2 /srv/runs/r1/workspace /workspace rw,nosuid,nodev - ext4 /dev/nvme0n1p2 rw",
            f"11 1 259:2 /var/lib/docker/containers/{cid}/hostname /etc/hostname ro,relatime - ext4 /dev/nvme0n1p2 rw",
            f"12 1 259:2 /var/lib/docker/containers/{cid}/hosts /etc/hosts ro,relatime - ext4 /dev/nvme0n1p2 rw",
            f"13 1 259:2 /var/lib/docker/containers/{cid}/resolv.conf /etc/resolv.conf ro,relatime - ext4 /dev/nvme0n1p2 rw",
            "14 2 0:127 /bus /proc/bus ro,nosuid,nodev,noexec - proc proc rw",
            "15 2 0:127 /fs /proc/fs ro,nosuid,nodev,noexec - proc proc rw",
            "16 2 0:127 /irq /proc/irq ro,nosuid,nodev,noexec - proc proc rw",
            "17 2 0:127 /sys /proc/sys ro,nosuid,nodev,noexec - proc proc rw",
            "18 2 0:127 /sysrq-trigger /proc/sysrq-trigger ro,nosuid,nodev,noexec - proc proc rw",
            "19 2 0:138 /null /proc/interrupts rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
            "20 2 0:138 /null /proc/kcore rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
            "21 2 0:138 /null /proc/keys rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
            "22 2 0:138 /null /proc/timer_list rw,nosuid - tmpfs tmpfs rw,size=65536k,mode=755",
        ]
        oci_mounts = "\n".join(oci_lines) + "\n"
        modes = {
            "/": stat.S_IFDIR, "/proc": stat.S_IFDIR, "/dev": stat.S_IFDIR,
            "/dev/pts": stat.S_IFDIR, "/sys": stat.S_IFDIR, "/sys/fs/cgroup": stat.S_IFDIR,
            "/dev/mqueue": stat.S_IFDIR, "/input": stat.S_IFDIR, "/tmp": stat.S_IFDIR,
            "/workspace": stat.S_IFDIR, "/etc/hostname": stat.S_IFREG,
            "/etc/hosts": stat.S_IFREG, "/etc/resolv.conf": stat.S_IFREG,
            "/proc/bus": stat.S_IFDIR, "/proc/fs": stat.S_IFDIR, "/proc/irq": stat.S_IFDIR,
            "/proc/sys": stat.S_IFDIR, "/proc/sysrq-trigger": stat.S_IFREG,
            "/proc/interrupts": stat.S_IFCHR, "/proc/kcore": stat.S_IFCHR,
            "/proc/keys": stat.S_IFCHR, "/proc/timer_list": stat.S_IFCHR,
        }
        res = attest.attest_snapshot(replace(GOOD, mountinfo=oci_mounts, modes=modes), SPEC)
        self.assertTrue(res.ok, res.violations)

        # AST-02: Writable /proc with NO protective submounts must fail closed.
        bare_proc = ROOT + TMP + "3 1 0:127 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw\n"
        self.reject(mountinfo=bare_proc, modes={**GOOD.modes, "/proc": stat.S_IFDIR})

        # AST-02: Dropping any single required ro or masked /proc submount must fail closed.
        for required_path in (
            "/proc/bus", "/proc/fs", "/proc/irq", "/proc/sys", "/proc/sysrq-trigger",
            "/proc/interrupts", "/proc/kcore", "/proc/keys", "/proc/timer_list",
        ):
            with self.subTest(missing=required_path):
                trimmed = "\n".join(ln for ln in oci_lines if f" {required_path} " not in ln) + "\n"
                self.reject(mountinfo=trimmed, modes=modes)

        # Reject /proc/kcore with wrong dev_id, wrong root, or non-S_IFCHR mode
        self.reject(mountinfo=oci_mounts.replace("20 2 0:138 /null /proc/kcore", "20 2 0:999 /null /proc/kcore"), modes=modes)
        self.reject(mountinfo=oci_mounts.replace("20 2 0:138 /null /proc/kcore", "20 2 0:138 / /proc/kcore"), modes=modes)
        self.reject(mountinfo=oci_mounts, modes={**modes, "/proc/kcore": stat.S_IFDIR})
        self.reject(mountinfo=oci_mounts, modes={**modes, "/proc/kcore": stat.S_IFSOCK})

        # Reject non-allowlisted /proc paths even with /null + S_IFCHR
        for bad_proc in ("/proc/fake", "/proc/sysrq-trigger"):
            bad = oci_mounts + f"23 2 0:138 /null {bad_proc} rw,nosuid - tmpfs tmpfs rw,size=65536k\n"
            if bad_proc == "/proc/sysrq-trigger":
                bad = oci_mounts.replace(
                    "18 2 0:127 /sysrq-trigger /proc/sysrq-trigger ro,nosuid,nodev,noexec - proc proc rw",
                    "18 2 0:138 /null /proc/sysrq-trigger rw,nosuid - tmpfs tmpfs rw,size=65536k",
                )
            self.reject(mountinfo=bad, modes={**modes, bad_proc: stat.S_IFCHR})

        # Reject /dev/shm (must run with --ipc=none) and oversized/unsafe /dev or /proc
        self.reject(mountinfo=oci_mounts + "24 3 0:150 / /dev/shm rw,nosuid,nodev,noexec - tmpfs shm rw,size=65536k\n",
                    modes={**modes, "/dev/shm": stat.S_IFDIR})
        self.reject(mountinfo=oci_mounts.replace("size=65536k,mode=755", "size=65537k,mode=755", 1), modes=modes)
        self.reject(mountinfo=oci_mounts.replace("rw,nosuid,nodev,noexec,relatime - proc", "rw,nosuid,nodev,relatime - proc"),
                    modes=modes)

        # AST-02: Reject arbitrary /fixture/hosts, short container IDs, rw, host /etc root, mismatched filename, dir/socket, /etc/passwd
        self.reject(mountinfo=oci_mounts.replace(f"/var/lib/docker/containers/{cid}/hosts", "/fixture/hosts"), modes=modes)
        self.reject(mountinfo=oci_mounts.replace(f"/var/lib/docker/containers/{cid}/hosts", "/var/lib/docker/containers/abc/hosts"), modes=modes)
        self.reject(mountinfo=oci_mounts.replace("/etc/hosts ro,", "/etc/hosts rw,"), modes=modes)
        self.reject(mountinfo=oci_mounts.replace(f"/var/lib/docker/containers/{cid}/hosts", "/etc/hosts"), modes=modes)
        self.reject(mountinfo=oci_mounts.replace(f"/var/lib/docker/containers/{cid}/hosts", f"/var/lib/docker/containers/{cid}/other"),
                    modes=modes)
        self.reject(mountinfo=oci_mounts, modes={**modes, "/etc/hosts": stat.S_IFDIR})
        self.reject(mountinfo=oci_mounts, modes={**modes, "/etc/hosts": stat.S_IFSOCK})
        self.reject(mountinfo=oci_mounts + "25 1 259:2 /var/lib/x/passwd /etc/passwd ro - ext4 /dev/nvme0n1p2 rw\n",
                    modes={**modes, "/etc/passwd": stat.S_IFREG})

        # Reject rw bind from /dev subpath onto /workspace
        self.reject(mountinfo=oci_mounts.replace("/srv/runs/r1/workspace /workspace", "/dev/shm /workspace"), modes=modes)

    def test_attest_pid_mode_resolver_fallback(self):
        original = attest._open
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "42"
            (base / "net").mkdir(parents=True)
            (base / "root/tmp").mkdir(parents=True)
            for name, value in {"mountinfo": ROOT + TMP, "status": STATUS, "net/dev": DEV,
                                "net/route": HEADER, "net/ipv6_route": "",
                                "stat": "42 (a ) b) S " + "0 " * 18 + "51"}.items():
                (base / name).write_text(value)

            def fixture_eacces(stack, parent, name, flags=attest._DIR):
                if name == "root":
                    raise PermissionError("simulated rootful EACCES on /proc/<pid>/root")
                return original(stack, parent, tmp if name == "/proc" else name, flags)

            with patch.object(attest, "_open", fixture_eacces):
                # Without mode_resolver, EACCES fails closed.
                self.assertFalse(attest.attest_pid(42, SPEC).ok)
                # With mode_resolver, full pinned /proc reads + starttime verification succeed.
                res = attest.attest_pid(
                    42, SPEC, mode_resolver=lambda parsed: {entry[0]: stat.S_IFDIR for entry in parsed}
                )
                self.assertTrue(res.ok, res.violations)
                # Bad modes from resolver still fail closed.
                bad = attest.attest_pid(
                    42, SPEC, mode_resolver=lambda parsed: {entry[0]: stat.S_IFSOCK for entry in parsed}
                )
                self.assertFalse(bad.ok)
