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
STATUS = ("Uid: 1000 1000 1000 1000\nCapEff: 0\nCapPrm: 0\nCapInh: 0\n"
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

    def test_escaped_socket(self):
        line = r"3 1 0:3 / /workspace/in\040put ro - ext4 /dev/x rw"
        s = replace(GOOD, mountinfo=ROOT + line,
                    modes={**GOOD.modes, "/workspace/in put": stat.S_IFREG})
        self.assertTrue(attest.attest_snapshot(s, SPEC).ok)
        self.reject(mountinfo=s.mountinfo, modes={**s.modes, "/workspace/in put": stat.S_IFSOCK})

    def test_status(self):
        for key in ("CapEff", "CapPrm", "CapInh", "CapAmb"):
            self.reject(status=STATUS.replace(key + ": 0", key + ": 1"))
        self.reject(status=STATUS.replace("1000", "0"))
        self.reject(status=STATUS.replace("Seccomp: 2", ""))
        self.reject(status=STATUS.replace("Privs: 1", "Privs: 0"))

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
