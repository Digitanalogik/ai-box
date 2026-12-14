"""C1 contract migration. The tests never execute a binary."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab.gvisor import Blocked, launch
from tests.test_preflight import metadata
from tools import runsc_preflight as pf


class MetadataContract(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe = Path(tmp.name) / "fixture"
        self.exe.write_bytes(b"fixture")
        self.pin = dict(version="fixture", runsc_sha256=hashlib.sha256(b"fixture").hexdigest())

    def check(self, data, version=b"runsc version fixture\nspec: 1.2.0\n"):
        self.calls = []
        def run(cmd):
            self.calls.append(cmd[-1])
            return version if cmd[-1] == "--version" else data
        return pf.run_preflight(str(self.exe), self.pin, run)

    def test_exact_section_counts(self):
        points_hdr = f"POINTS ({len(pf.NEED['points'])})".encode()
        for value in (metadata().replace(points_hdr, b"POINTS (999)"),
                      metadata().replace(b"SINKS (1)", b"SINKS (0)"),
                      metadata()+b"unexpected\n", metadata().replace(b"time|", b"time|time|",1)):
            with self.subTest(value=value[:40]):
                self.assertEqual(self.check(value)[1], ("METADATA_AMBIGUOUS",))

    def test_required_optional_fields(self):
        result, reasons = self.check(metadata().replace(b"[fd_path]", b"[]"))
        self.assertIn("METADATA_MISSING", reasons)
        self.assertEqual(result["missing"]["syscall/openat/exit"], ["fd_path"])
        self.assertFalse(result["metadata_verified"])

    def test_no_metadata_call_on_bad_version(self):
        self.assertEqual(self.check(metadata(), b"fixture\n")[1], ("VERSION_FORMAT_UNKNOWN",))
        self.assertEqual(self.calls, ["--version"])
        self.assertEqual(self.check(metadata(), b"runsc version wrong\nspec: 1\n")[1],
                         ("VERSION_MISMATCH",))
        self.assertEqual(self.calls, ["--version"])

    def test_limit_and_config(self):
        self.assertIn("OUTPUT_LIMIT", self.check(b"x"*(pf.MAX_OUTPUT+1))[1])
        for raw in ('{"sink":"remote","sink":"remote"}', "{}", "[]", "x"*17000):
            self.exe.write_text(raw)
            with self.assertRaises(pf.PreflightError):
                pf.load_required(self.exe)

    def test_non_regular_binary_does_not_launch(self):
        self.exe.write_text(json.dumps(self.pin))
        with self.assertRaisesRegex(Blocked, "binary check failed"):
            launch(manifest_path=self.exe, which=lambda _: str(self.exe.parent))
