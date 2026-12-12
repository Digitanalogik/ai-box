"""Fail-closed gates for the pinned runsc and the target-runtime scaffolding."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import lab.gvisor as scaffold
from lab.gvisor import Blocked
from tools.runsc_preflight import NEED, load_manifest, run_preflight


def metadata_bytes():
    lines = ["Name: " + NEED["sink"]]
    fields = "|".join(NEED["context"])
    lines += [f"Name: {p}, optional fields: [], context fields: [{fields}]"
              for p in NEED["points"]]
    return "\n".join(lines).encode()


class Pin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "runsc"
        self.bin.write_bytes(b"fixture binary")
        self.manifest = {"version": "release-fixture",
                         "runsc_sha256": hashlib.sha256(self.bin.read_bytes()).hexdigest()}

    def runner(self, version=b"release-fixture\n", meta=None):
        meta = metadata_bytes() if meta is None else meta
        return lambda cmd: version if cmd[-1] == "--version" else meta

    def test_pass_records_full_result(self):
        record, failures = run_preflight(str(self.bin), self.manifest, self.runner())
        self.assertEqual(failures, ())
        self.assertEqual(record["missing"], {})
        self.assertFalse(record["runtime_verified"])
        self.assertEqual(record["pinned_version"], "release-fixture")

    def test_version_must_match_exactly(self):
        _, failures = run_preflight(str(self.bin), self.manifest,
                                    self.runner(version=b"release-other\n"))
        self.assertIn("version does not match the pin", failures)

    def test_untrusted_binary_returns_no_record(self):
        for exe, pin in ((str(self.bin), {**self.manifest, "runsc_sha256": "0" * 64}),
                         (None, self.manifest)):
            record, failures = run_preflight(exe, pin, self.runner())
            self.assertIsNone(record)
            self.assertTrue(failures)

    def test_cli_digest_conflict_is_blocked(self):
        record, _ = run_preflight(str(self.bin), self.manifest, self.runner(),
                                  expected_sha="f" * 64)
        self.assertIsNone(record)

    def test_metadata_gap_is_reported(self):
        record, failures = run_preflight(str(self.bin), self.manifest, self.runner(meta=b""))
        self.assertTrue(record["missing"])
        self.assertIn("point, field, sink or format mismatch", failures)

    def test_manifest_fails_closed(self):
        path = self.dir / "pinned.json"
        for bad in ({}, {"version": "", "runsc_sha256": "0" * 64},
                    {"version": "v", "runsc_sha256": "x" * 64}, []):
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manifest(path)
        path.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.assertEqual(load_manifest(path)["version"], "release-fixture")

    def test_shipped_pin_is_empty(self):
        # The repository ships no trusted binary pin; task 0.6 fills it from
        # an approved release publication.
        with self.assertRaises(ValueError):
            load_manifest()


class LabScaffold(unittest.TestCase):
    def test_requirements_fail_closed_without_binary(self):
        ok, reasons = scaffold.requirements(which=lambda _name: None)
        self.assertFalse(ok)
        self.assertTrue(reasons)

    def test_requirements_fail_closed_with_untrusted_binary(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        exe = Path(tmp.name) / "runsc"
        exe.write_bytes(b"fixture")
        ok, _ = scaffold.requirements(which=lambda _name: str(exe))
        self.assertFalse(ok)

    def test_launch_never_falls_back(self):
        for kwargs in ({}, {"which": lambda _name: "/bin/true"}):
            with self.assertRaises(Blocked):
                scaffold.launch(**kwargs)

    def test_case_plan_covers_backlog_1_2_and_1_8(self):
        plan = scaffold.case_plan()
        for name in scaffold.TARGET_CASES + scaffold.TARGET_ONLY:
            self.assertIn(name, plan)
            self.assertIn("proof", plan[name])


if __name__ == "__main__":
    unittest.main()