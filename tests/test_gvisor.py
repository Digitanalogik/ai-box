"""Fail-closed gates for the pinned runsc and the target-runtime scaffolding."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import lab.gvisor as scaffold
from lab.gvisor import Blocked
from tools.runsc_preflight import NEED, load_manifest, run_preflight


def metadata_bytes(points=None):
    """Upstream `runsc trace metadata` layout (gVisor release-20261207.4)."""
    points = NEED["points"] if points is None else points
    fields = "|".join(NEED["context"])
    lines = [f"POINTS ({len(points)})"]
    lines += [f"Name: {p}, optional fields: [fd_path], context fields: [{fields}]" for p in points]
    lines += ["", "SINKS (1)", "Name: " + NEED["sink"]]
    return "\n".join(lines).encode()


def version_bytes(label):
    """Upstream `runsc --version` layout: exactly two lines."""
    return f"runsc version {label}\nspec: 1.2.0\n".encode()


class Pin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "runsc"
        self.bin.write_bytes(b"fixture binary")
        self.manifest = {"version": "release-fixture",
                         "runsc_sha256": hashlib.sha256(self.bin.read_bytes()).hexdigest()}

    def runner(self, version=None, meta=None):
        version = version_bytes("release-fixture") if version is None else version
        meta = metadata_bytes() if meta is None else meta
        return lambda cmd: version if cmd[-1] == "--version" else meta

    def test_pass_records_full_result(self):
        record, failures = run_preflight(str(self.bin), self.manifest, self.runner())
        self.assertEqual(failures, ())
        self.assertEqual(record["missing"], {})
        self.assertTrue(record["metadata_verified"])
        self.assertFalse(record["runtime_verified"])
        self.assertEqual(record["pinned_version"], "release-fixture")

    def test_version_must_match_exactly(self):
        for version, reason in ((version_bytes("release-other"), "VERSION_MISMATCH"),
                                (b"release-fixture\n", "VERSION_FORMAT_UNKNOWN")):
            record, failures = run_preflight(str(self.bin), self.manifest,
                                             self.runner(version=version))
            self.assertIn(reason, failures)
            self.assertFalse(record["metadata_verified"])

    def test_untrusted_binary_returns_no_record(self):
        for exe, pin in ((str(self.bin), {**self.manifest, "runsc_sha256": "0" * 64}),
                         (None, self.manifest)):
            record, failures = run_preflight(exe, pin, self.runner())
            self.assertIsNone(record)
            self.assertTrue(failures)

    def test_cli_digest_conflict_is_blocked(self):
        record, failures = run_preflight(str(self.bin), self.manifest, self.runner(),
                                         expected_sha="f" * 64)
        self.assertIsNone(record)
        self.assertEqual(failures, ("CLI_DIGEST_CONFLICT",))

    def test_metadata_gap_is_reported(self):
        record, failures = run_preflight(str(self.bin), self.manifest,
                                         self.runner(meta=metadata_bytes(NEED["points"][1:])))
        self.assertTrue(record["missing"])
        self.assertIn("METADATA_MISSING", failures)

    def test_manifest_fails_closed(self):
        path = self.dir / "pinned.json"
        for bad in ({}, {"version": "", "runsc_sha256": "0" * 64},
                    {"version": "v", "runsc_sha256": "x" * 64}, []):
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manifest(path)
        # Ambiguous: a decoy digest first, the real one last (last-wins JSON).
        path.write_text('{"version": "release-fixture", "runsc_sha256": "%s", '
                        '"runsc_sha256": "%s"}' % ("0" * 64, self.manifest["runsc_sha256"]),
                        encoding="utf-8")
        with self.assertRaises(ValueError):
            load_manifest(path)
        path.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.assertEqual(load_manifest(path)["version"], "release-fixture")

    def test_empty_pin_fixture_fails_closed(self):
        # The placeholder shape as an explicit fixture, so the first approved
        # pin in sensor/gvisor/pinned.json does not break this test.
        path = self.dir / "pinned.json"
        for text in ("", json.dumps({"scope": "fixture", "version": "", "runsc_sha256": "",
                                     "release_ref": "", "notes": ""})):
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manifest(path)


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
