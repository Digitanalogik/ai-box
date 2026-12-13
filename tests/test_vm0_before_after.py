"""The 2e5c258 counterexamples against VM-0a, the runner and a static safety check."""
import ast
import contextlib
import io
import json
from pathlib import Path
import unittest

from lab.vm0 import before, offline

ROOT = Path(__file__).resolve().parents[1]
NEW = ("reasons", "strict", "distribution", "startup", "cuts", "isolation", "pair", "lifecycle",
       "fixtures", "doubles", "summary", "before", "offline")
FORBIDDEN_IMPORTS = {"subprocess", "socket", "shutil", "os", "urllib", "http", "ftplib", "ssl",
                     "ctypes", "multiprocessing", "threading", "asyncio", "signal", "tempfile",
                     "pty", "select", "selectors", "requests", "zipfile", "tarfile", "glob",
                     "importlib", "pickle", "marshal"}
FORBIDDEN_BUILTINS = {"open", "eval", "exec", "compile", "__import__", "breakpoint"}
FORBIDDEN_METHODS = {"system", "popen", "Popen", "unlink", "rmtree", "rmdir", "removedirs",
                     "remove", "rename", "kill", "killpg", "fork", "execv", "execve", "spawnv",
                     "write_text", "write_bytes", "mkdir", "makedirs", "symlink_to", "hardlink_to",
                     "chmod", "chown", "touch", "extractall", "extract", "connect", "bind",
                     "listen", "sendall", "send", "recv"}


class BeforeAfter(unittest.TestCase):
    def test_every_counterexample_is_blocked_or_corrected(self):
        rows = before.rows()
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), 26)
        self.assertEqual(len(set(ids)), len(ids))
        failed = [(r["id"], r["after"]) for r in rows if not r["pass"]]
        self.assertEqual(failed, [])
        self.assertIn("| H1 |", before.markdown(rows))

    def test_before_values_come_from_the_review_files(self):
        hm = before.load("host-mocks.json")
        ev = before.load("vm-evidence.json")
        self.assertTrue(all(hm[k]["delete_requested"] for k in hm))
        self.assertEqual(ev["empty"]["not_run"], 13)
        self.assertIn("VM-1", ev["empty"]["hint"])
        self.assertEqual(ev["step12_loss_after_last"]["verdict"], "PASS")
        self.assertEqual(before.load("vm-profile.json")["amd64"]["raw"], [76, 77])
        rows = {r["id"]: r for r in before.rows()}
        self.assertEqual(rows["H1"]["before"], "rc 1, delete requested True")
        self.assertIn("run started True", rows["H3"]["before"])

    def test_runner_has_no_arguments_and_reports(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(offline.main([]), 0)
        text = out.getvalue()
        self.assertIn("rows 26, passed 26, failed none", text)
        summary = json.loads(text.split("## Redacted summary of the synthetic happy path\n")[1].split("\nrows")[0])
        self.assertFalse(summary["recommend_vm1"] or summary["advance"] or summary["runtime_verified"])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(offline.main(["--live"]), 2)


def violations(tree):
    """(line, what) for every forbidden import or call in a parsed module."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            roots = {(node.module or "").split(".")[0]}
        else:
            roots = set()
        found += [(node.lineno, r) for r in roots & FORBIDDEN_IMPORTS]
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in FORBIDDEN_BUILTINS | FORBIDDEN_METHODS:
                found.append((node.lineno, f.id))
            elif isinstance(f, ast.Attribute) and f.attr in FORBIDDEN_METHODS:
                found.append((node.lineno, f.attr))
    return found


class StaticSafety(unittest.TestCase):
    """The new modules have no route to a process, socket, file write or deletion."""

    def test_no_side_effect_imports_or_calls(self):
        for name in NEW:
            path = ROOT / "lab" / "vm0" / f"{name}.py"
            self.assertEqual(violations(ast.parse(path.read_text(), str(path))), [], name)

    def test_checker_sees_side_effects(self):
        bad = ("import subprocess\nfrom os import path\nimport shutil as s\nopen('x', 'w')\n"
               "Path('x').unlink()\ns.rmtree('x')\nsock.connect(('h', 1))\n")
        found = {what for _, what in violations(ast.parse(bad))}
        self.assertEqual(found, {"subprocess", "os", "shutil", "open", "unlink", "rmtree", "connect"})

    def test_existing_vm0_files_are_still_present(self):
        present = {p.name for p in (ROOT / "lab" / "vm0").iterdir() if p.is_file()}
        original = {"README.md", "__init__.py", "canary.c", "config.template.json", "evidence.py",
                    "session.template.json", "wire.py"}
        self.assertTrue(original | {f"{n}.py" for n in NEW} | {"CARD.md"} <= present)


if __name__ == "__main__":
    unittest.main()
