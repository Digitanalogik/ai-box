"""Exercise W01 only in throwaway repositories with sandboxed Git configuration."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.worktrees import OUTPUTS, allowed, required


class WorktreeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sandbox W01 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project with spaces"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                        GIT_AUTHOR_EMAIL="fixture@example.invalid",
                        GIT_COMMITTER_EMAIL="fixture@example.invalid")
        self.git("init", "-b", "master")
        (self.root / "tools").mkdir()
        shutil.copyfile(Path(__file__).with_name("worktrees.py"), self.root / "tools/worktrees.py")
        self.git("add", "tools/worktrees.py")
        self.git("commit", "-m", "starting point")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], env=self.env, cwd=cwd or self.root,
                                       stderr=subprocess.STDOUT, text=True).strip()

    def helper(self, *args, ok=True):
        proc = subprocess.run([sys.executable, "-B", "tools/worktrees.py", *args],
                              env=self.env, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode == 0, ok, (proc.stdout, proc.stderr))
        return proc.stdout.strip()

    def tree(self, role):
        return self.root.with_name(self.root.name + "-w01-" + role)

    def deliver(self, role):
        path = self.tree(role)
        for name in sorted(required(role)):
            dest = path / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(f"fixture {role} {name}\n", encoding="utf-8")
        self.git("add", "--", *sorted(required(role)), cwd=path)
        self.git("commit", "-m", f"fixture {role}", cwd=path)

    def test_setup_idempotent_and_integration(self):
        self.helper("plan")
        self.assertFalse(self.tree("sensor").exists())
        self.helper("start")
        for role in OUTPUTS:
            self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.tree(role)), self.base)
            for other in set(OUTPUTS) - {role}:
                self.assertFalse(allowed(role) & allowed(other))
            self.deliver(role)
        self.helper("start")
        self.helper("check")
        tips = [self.helper("check", r) for r in ("contracts", "receiver", "sensor")]
        self.git("switch", "-c", "integration/w01", "w01/base")
        for sha in tips:
            self.git("merge", "--no-ff", "--no-edit", sha)
        self.git("switch", "master")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.git("merge", "--ff-only", "integration/w01")
        for sha in tips:
            self.git("merge-base", "--is-ancestor", sha, "HEAD")
        self.helper("start", ok=False)

    def test_collision_never_adopts_an_existing_directory(self):
        self.tree("contracts").mkdir()
        self.helper("start", ok=False)
        self.assertFalse(self.tree("sensor").exists())
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "master")

    def test_dirty_primary_and_incomplete_or_dirty_delivery(self):
        marker = self.root / "pending"
        marker.touch()
        self.helper("start", ok=False)
        marker.unlink()
        self.helper("start")
        self.helper("check", "sensor", ok=False)
        self.deliver("sensor")
        (self.tree("sensor") / "pending").touch()
        self.helper("check", "sensor", ok=False)

    def test_scope_applies_to_reverted_intermediate_change(self):
        self.helper("start")
        path = self.tree("receiver")
        (path / "outside").touch()
        self.git("add", "outside", cwd=path)
        self.git("commit", "-m", "outside", cwd=path)
        self.git("revert", "--no-edit", "HEAD", cwd=path)
        self.deliver("receiver")
        self.helper("check", "receiver", ok=False)

    def test_partial_delivery_detected(self):
        self.helper("start")
        path = self.tree("contracts")
        dest = path / "tests/test_w01_contracts.py"
        dest.parent.mkdir()
        dest.write_text("# fixture\n")
        self.git("add", "tests/test_w01_contracts.py", cwd=path)
        self.git("commit", "-m", "partial", cwd=path)
        self.helper("check", "contracts", ok=False)

    def test_existing_main_is_supported(self):
        self.git("branch", "-m", "main")
        self.helper("start")
        self.deliver("receiver")
        self.assertEqual(self.helper("check", "receiver"),
                         self.git("rev-parse", "w01/receiver"))
