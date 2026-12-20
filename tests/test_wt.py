"""Unit tests for the modern local Git worktree helper (tools/wt.py)."""
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import wt


class WorktreeHelper(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name)
        self.repo = self.parent / "demo-repo"
        self.repo.mkdir()
        self.git(self.repo, "init", "-b", "master")
        self.git(self.repo, "config", "user.name", "Test User")
        self.git(self.repo, "config", "user.email", "test@example.invalid")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        self.git(self.repo, "add", "README.md")
        self.git(self.repo, "commit", "-m", "initial")

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    def run_wt(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            wt.main(list(argv), cwd=self.repo)
        return out.getvalue(), err.getvalue()

    def test_create_check_merge_and_remove_lifecycle(self):
        self.run_wt("create", "m1-gateway")
        sibling = self.parent / "demo-repo-m1-gateway"
        self.assertTrue(sibling.is_dir())

        # Uncommitted change fails check and refuses remove.
        (sibling / "notes.txt").write_text("hello\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_wt("check", "m1-gateway")
        with self.assertRaises(SystemExit):
            self.run_wt("remove", "m1-gateway")

        # Clean commit passes check, refuses unmerged remove by default.
        self.git(sibling, "add", "notes.txt")
        self.git(sibling, "commit", "-m", "[M1 gateway] add notes")
        stdout, _ = self.run_wt("check", "m1-gateway")
        self.assertEqual(len(stdout.strip()), 40)
        with self.assertRaises(SystemExit):
            self.run_wt("remove", "m1-gateway")

        # After merging into master, safe remove succeeds cleanly.
        self.git(self.repo, "merge", "--no-ff", "-m", "merge m1-gateway", "feat/m1-gateway")
        self.run_wt("remove", "m1-gateway")
        self.assertFalse(sibling.exists())

    def test_rejects_invalid_slice_names(self):
        for bad in ("../escape", "BadCaps", "a", "has space", "-leading"):
            with self.subTest(bad):
                with self.assertRaises(SystemExit):
                    self.run_wt("create", bad)

    def test_allow_unmerged_removes_clean_abandoned_worktree(self):
        self.run_wt("create", "m1-spike")
        sibling = self.parent / "demo-repo-m1-spike"
        (sibling / "tmp.txt").write_text("spike\n", encoding="utf-8")
        self.git(sibling, "add", "tmp.txt")
        self.git(sibling, "commit", "-m", "spike")
        self.run_wt("remove", "m1-spike", "--allow-unmerged")
        self.assertFalse(sibling.exists())


if __name__ == "__main__":
    unittest.main()
