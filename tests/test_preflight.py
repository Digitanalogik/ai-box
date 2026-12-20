"""CLI outcomes of the runsc preflight with simulated commands. Nothing is executed."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import tools.runsc_preflight as pf

LABEL = "release-fixture"


def metadata():
    fields = "|".join(pf.NEED["context"])
    lines = [f"POINTS ({len(pf.NEED['points'])})"]
    lines += [f"Name: {p}, optional fields: [fd_path], context fields: [{fields}]"
              for p in pf.NEED["points"]]
    return ("\n".join(lines + ["", "SINKS (1)", "Name: " + pf.NEED["sink"]]) + "\n").encode()


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.exe = self.dir / "runsc"
        self.exe.write_bytes(b"fixture binary")
        self.digest = hashlib.sha256(b"fixture binary").hexdigest()
        self.pin = self.dir / "pinned.json"
        self.pin.write_text(json.dumps({"version": LABEL, "release_ref": "fixture", "runsc_sha256": self.digest}),
                            encoding="utf-8")
        self.records = self.dir / "records"
        self.reset()

    def reset(self, **outputs):
        shutil.rmtree(self.records, ignore_errors=True)
        self.outputs = {"--version": f"runsc version {LABEL}\nspec: 1.2.0\n".encode(),
                        "metadata": metadata(), **outputs}
        self.executed = []

    def fake_run(self, cmd, **kwargs):
        # Digest of what execve(cmd[0]) would run in the child.
        fds = kwargs.get("pass_fds", ())
        if cmd[0].startswith("/proc/self/fd/") and int(cmd[0].rsplit("/", 1)[1]) in fds:
            data = os.pread(int(cmd[0].rsplit("/", 1)[1]), 1 << 16, 0)
        else:
            data = Path(cmd[0]).read_bytes()
        self.executed.append(hashlib.sha256(data).hexdigest())
        value = self.outputs[cmd[-1]]
        if isinstance(value, BaseException):
            raise value
        return subprocess.CompletedProcess(cmd, 0, value, b"")

    def main(self, *extra, run=None):
        out, err, code = io.StringIO(), io.StringIO(), 0
        with (mock.patch.object(pf.shutil, "which", lambda name: str(self.exe)),
              mock.patch.object(pf.subprocess, "run", run or self.fake_run),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
            try:
                pf.main(["--manifest", str(self.pin), "--record-dir", str(self.records), *extra])
            except SystemExit as exc:
                code = exc.code
        records = ([json.loads(p.read_text(encoding="utf-8")) for p in self.records.glob("*.json")]
                   if self.records.is_dir() else [])
        return code, out.getvalue(), err.getvalue(), records

    def test_success_is_metadata_only(self):
        code, _, _, records = self.main()
        self.assertIn(code, (0, None))
        self.assertEqual(records[0]["status"], "metadata_verified")
        self.assertEqual(records[0]["reasons"], [])
        self.assertFalse(records[0]["runtime_verified"])
        self.assertEqual(self.executed, [self.digest] * 2)

    def test_trusted_failures_leave_one_bounded_blocked_record(self):
        cases = {
            "COMMAND_TIMEOUT": {"--version": subprocess.TimeoutExpired("runsc", 10)},
            "COMMAND_FAILED": {"metadata": subprocess.CalledProcessError(
                2, "runsc", b"", b"E" * 100_000)},
            "OUTPUT_EMPTY": {"--version": b""},
            "OUTPUT_NOT_UTF8": {"metadata": b"Name: \xff\n"},
            "METADATA_AMBIGUOUS": {"metadata": metadata() + metadata()},
            "VERSION_FORMAT_UNKNOWN": {"--version": LABEL.encode() + b"\n"},
        }
        for reason, outputs in cases.items():
            with self.subTest(reason):
                self.reset(**outputs)
                code, _, _, records = self.main()
                self.assertNotIn(code, (0, None))
                self.assertEqual(len(records), 1)
                self.assertEqual(records[0]["status"], "blocked")
                self.assertIn(reason, records[0]["reasons"])
                self.assertFalse(records[0]["metadata_verified"])
                self.assertFalse(records[0]["runtime_verified"])
                self.assertLess(len(json.dumps(records[0])), 4096)

    def test_untrusted_candidates_run_nothing(self):
        cases = (("DIGEST_MISMATCH", lambda: self.exe.write_bytes(b"other"), ()),
                 ("BINARY_UNREADABLE", lambda: (self.exe.unlink(), self.exe.mkdir()), ()),
                 ("CLI_DIGEST_CONFLICT", lambda: None, ("--expected-sha256", "f" * 64)),
                 ("PIN_DUPLICATE_FIELD", lambda: self.pin.write_text(
                     '{"version": "%s", "runsc_sha256": "%s", "runsc_sha256": "%s"}'
                     % (LABEL, "0" * 64, self.digest), encoding="utf-8"), ()),
                 ("PIN_EMPTY", lambda: self.pin.write_text(
                     '{"version": "", "runsc_sha256": ""}', encoding="utf-8"), ()))
        for reason, prepare, extra in cases:
            with self.subTest(reason):
                self.setUp()
                prepare()
                code, out, _, records = self.main(*extra)
                self.assertNotIn(code, (0, None))
                self.assertEqual(json.loads(out)["reasons"], [reason])
                self.assertEqual((self.executed, records), ([], []))

    def test_record_write_failure_blocks_with_fallback(self):
        self.records.write_text("not a directory", encoding="utf-8")
        code, _, err, _ = self.main()
        self.assertNotIn(code, (0, None))
        fallback = json.loads(err.splitlines()[0])
        self.assertIn("RECORD_WRITE_FAILED", fallback["reasons"])
        self.assertFalse(fallback["metadata_verified"] or fallback["runtime_verified"])

    def test_swapped_path_runs_only_the_hashed_file(self):
        def swap_then_run(cmd, **kwargs):
            if not self.executed:
                other = self.dir / "other"
                other.write_bytes(b"other")
                os.replace(other, self.exe)
            return self.fake_run(cmd, **kwargs)
        code, _, _, records = self.main(run=swap_then_run)
        self.assertNotIn(code, (0, None))
        self.assertEqual(self.executed, [self.digest] * 2)
        self.assertIn("BINARY_CHANGED", records[0]["reasons"])


if __name__ == "__main__":
    unittest.main()
