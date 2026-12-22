"""tools/covered.py, in a small repository of its own."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools import covered

LIMIT = '''def check(size):
    if size > 5:
        raise ValueError("too large")
    return size
'''
TEST = '''import unittest
from box.limit import check

class Limit(unittest.TestCase):
    def test_limit(self):
        {}
'''


@unittest.skipUnless(hasattr(sys, "monitoring"), "needs Python 3.12")
class Covered(unittest.TestCase):
    def test_a_line_that_loses_its_last_test_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)

            def commit():
                for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=Test User", "-c",
                                "user.email=test@example.invalid", "commit", "-qm", "step"]):
                    subprocess.run(["git", *command], cwd=repo, check=True)

            def compare(base):
                return subprocess.run([sys.executable, "-B", "-m", "tools.covered", base], cwd=repo,
                                      capture_output=True, text=True)

            for name, text in {"box/limit.py": LIMIT, "tests/test_small.py": TEST.format("check(5)"),
                               "tests/test_large.py": TEST.format("self.assertRaises(ValueError, check, 6)")}.items():
                (repo / name).parent.mkdir(exist_ok=True)
                (repo / name).write_text(text, encoding="utf-8")
            (repo / "tools").mkdir()
            shutil.copy(covered.__file__, repo / "tools")
            commit()
            (repo / "tests/test_large.py").unlink()
            self.assertIn("Commit first", compare("HEAD").stderr)
            commit()
            result = compare("HEAD~1")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout.splitlines(), [
                'box/limit.py · check · raise ValueError("too large")', "Lines that lost their last test: 1"])
            (repo / "box/limit.py").write_text("def check(size):\n    return size\n", encoding="utf-8")
            commit()
            result = compare("HEAD~2")
            self.assertEqual((result.returncode, result.stdout), (0, "Lines that lost their last test: 0\n"))
            (repo / "tests/test_small.py").write_text(TEST.format("self.fail()"), encoding="utf-8")
            commit()
            result = compare("HEAD~1")
            self.assertEqual(result.returncode, 1)
            self.assertIn("A test fails in the new version.", result.stderr)


if __name__ == "__main__":
    unittest.main()
