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
        line = r"3 1 0:3 / /workspace/in\040put ro - ext4 /dev/x rw"
        s = replace(GOOD, mountinfo=ROOT + line,
                    modes={**GOOD.modes, "/workspace/in put": stat.S_IFREG})
        self.assertTrue(attest.attest_snapshot(s, SPEC).ok)
        self.reject(mountinfo=s.mountinfo, modes={**s.modes, "/workspace/in put": stat.S_IFSOCK})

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
