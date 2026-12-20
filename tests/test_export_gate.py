"""Positive and adversarial filesystem tests for the M1.3 export gate."""
import errno
import hashlib
import json
import os
import socket
import stat
import tarfile
import tempfile
import threading
import unittest

from export import approval, diff_gate, packager


def make_tree(root, files):
    """files: {rel: bytes or (bytes, mode)} -> a real tree under root."""
    for rel, value in files.items():
        data, mode = value if isinstance(value, tuple) else (value, 0o644)
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        os.chmod(path, mode)
    return root


def call_within(fn, timeout=5.0):
    """Run fn on a daemon thread; fail the test instead of hanging on a FIFO."""
    box = {}

    def run():
        try:
            box["result"] = fn()
        except BaseException as exc:
            box["error"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise AssertionError("call did not return within %.1fs" % timeout)
    if "error" in box:
        raise box["error"]
    return box["result"]


class PackagerClean(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp
        self.root = os.path.join(tmp.name, "ws")
        os.makedirs(self.root)
        self.out = os.path.join(tmp.name, "export", "artifact.tar")
        os.makedirs(os.path.dirname(self.out))

    def test_clean_tree_packs_and_is_deterministic(self):
        make_tree(self.root, {"a.txt": b"alpha", "sub/b.txt": b"beta",
                              "run.sh": (b"#!/bin/sh\n", 0o755)})
        first = packager.pack(self.root, self.out)
        self.assertTrue(first.ok, first.problems)
        self.assertRegex(first.sha256, r"^[a-f0-9]{64}$")
        self.assertEqual((first.files, first.bytes), (3, 5 + 4 + 10))
        # Different mtimes must not change a single byte of the artifact.
        os.utime(os.path.join(self.root, "a.txt"), (0, 1234567890))
        os.utime(os.path.join(self.root, "sub"), (0, 987654321))
        second = packager.pack(self.root, self.out)
        self.assertEqual(first.sha256, second.sha256)
        with tarfile.open(self.out) as tf:
            self.assertEqual(tf.getnames(), ["a.txt", "run.sh", "sub/b.txt"])

    def test_tar_headers_are_normalized(self):
        make_tree(self.root, {"a.txt": b"a", "run.sh": (b"r", 0o700)})
        packager.pack(self.root, self.out)
        with tarfile.open(self.out) as tf:
            members = {m.name: m for m in tf.getmembers()}
        self.assertEqual(set(members), {"a.txt", "run.sh"})
        for m in members.values():
            self.assertEqual((m.mtime, m.uid, m.gid, m.uname, m.gname), (0, 0, 0, "", ""))
        self.assertEqual(members["run.sh"].mode, 0o755)
        self.assertEqual(members["a.txt"].mode, 0o644)

    def test_empty_tree_still_hashes(self):
        res = packager.pack(self.root, self.out)
        self.assertTrue(res.ok)
        self.assertEqual((res.files, res.bytes), (0, 0))
        self.assertRegex(res.sha256, r"^[a-f0-9]{64}$")
        self.assertEqual(packager.pack(self.root).sha256, res.sha256)

    def test_build_caches_and_git_never_leave(self):
        make_tree(self.root, {"keep.txt": b"k", ".venv/lib/x.py": b"v",
                              "p/__pycache__/m.pyc": b"p", ".git/config": b"[core]",
                              "node_modules/pkg/i.js": b"n"})
        res = packager.pack(self.root, self.out)
        self.assertTrue(res.ok, res.problems)
        with tarfile.open(self.out) as tf:
            self.assertEqual(tf.getnames(), ["keep.txt"])

    def test_limits_fail_closed(self):
        make_tree(self.root, {"big.bin": b"x" * 64, "small.txt": b"y"})
        res = packager.pack(self.root, self.out,
                            limits=packager.ExportLimits(max_file_bytes=32))
        self.assertEqual([(p.kind, p.path) for p in res.problems],
                         [("file_too_large", "big.bin")])
        self.assertIsNone(res.sha256)
        self.assertFalse(os.path.exists(self.out))
        res = packager.pack(self.root, self.out, limits=packager.ExportLimits(max_files=1))
        self.assertIn("too_many_files", {p.kind for p in res.problems})
        self.assertFalse(os.path.exists(self.out))
        res = packager.pack(self.root, self.out,
                            limits=packager.ExportLimits(max_total_bytes=8, max_file_bytes=64))
        self.assertIn("export_too_large", {p.kind for p in res.problems})
        self.assertFalse(os.path.exists(self.out))

    def test_limits_reject_invalid_values(self):
        for bad in ({"max_file_bytes": 0}, {"max_files": True}, {"max_total_bytes": 1.5}):
            with self.assertRaises(ValueError):
                packager.ExportLimits(**bad)

    def test_pack_leaves_no_temp_files(self):
        make_tree(self.root, {"a.txt": b"a"})
        res = packager.pack(self.root, self.out)
        self.assertTrue(res.ok, res.problems)
        leftovers = [n for n in os.listdir(os.path.dirname(self.out)) if n != "artifact.tar"]
        self.assertEqual(leftovers, [])


class PackagerAdversarial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp
        self.root = os.path.join(tmp.name, "ws")
        os.makedirs(self.root)
        self.out = os.path.join(tmp.name, "export", "artifact.tar")
        os.makedirs(os.path.dirname(self.out))

    def problems_of(self, res):
        return [(p.kind, p.path) for p in res.problems]

    def test_file_symlink_outside_root_is_rejected(self):
        secret = os.path.join(self.tmp.name, "secret.txt")
        with open(secret, "wb") as fh:
            fh.write(b"TOPSECRET")
        os.symlink(secret, os.path.join(self.root, "leak.txt"))
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res), [("symlink", "leak.txt")])
        self.assertIsNone(res.sha256)
        self.assertFalse(os.path.exists(self.out))

    def test_symlink_to_fifo_outside_root_does_not_block(self):
        fifo = os.path.join(self.tmp.name, "ext.fifo")
        os.mkfifo(fifo)
        os.symlink(fifo, os.path.join(self.root, "link"))
        res = call_within(lambda: packager.pack(self.root, self.out), timeout=5.0)
        self.assertEqual(self.problems_of(res), [("symlink", "link")])
        self.assertFalse(os.path.exists(self.out))

    def test_directory_symlink_is_not_traversed(self):
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, "secret.txt"), "wb") as fh:
            fh.write(b"S")
        os.symlink(outside, os.path.join(self.root, "out"))
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res), [("symlink", "out")])
        self.assertFalse(os.path.exists(self.out))

    def test_symlink_loop_is_rejected(self):
        os.symlink("loop", os.path.join(self.root, "loop"))
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res), [("symlink", "loop")])

    def test_hard_link_is_rejected(self):
        with open(os.path.join(self.root, "a.txt"), "wb") as fh:
            fh.write(b"same")
        os.link(os.path.join(self.root, "a.txt"), os.path.join(self.root, "b.txt"))
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res),
                         [("hard_link", "a.txt"), ("hard_link", "b.txt")])
        self.assertFalse(os.path.exists(self.out))

    def test_fifo_is_rejected_without_hanging(self):
        os.mkfifo(os.path.join(self.root, "pipe"))
        res = call_within(lambda: packager.pack(self.root, self.out), timeout=5.0)
        self.assertEqual(self.problems_of(res), [("special_file", "pipe")])
        self.assertFalse(os.path.exists(self.out))

    def test_unix_socket_is_rejected(self):
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        sock.bind(os.path.join(self.root, "s.sock"))
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res), [("special_file", "s.sock")])

    def test_ambiguous_names_are_rejected(self):
        for name in ("ok\x01.txt", "back\\slash.txt", "trail.txt ", " lead.txt"):
            with open(os.path.join(self.root, name), "wb") as fh:
                fh.write(b"x")
        with open(os.path.join(self.root.encode(), b"\xff\xfe.txt"), "wb") as fh:
            fh.write(b"x")
        res = packager.pack(self.root, self.out)
        self.assertEqual(len(res.problems), 5)
        self.assertTrue(all(p.kind == "ambiguous_path" for p in res.problems))
        self.assertFalse(os.path.exists(self.out))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_unreadable_file_is_a_problem(self):
        path = os.path.join(self.root, "locked.txt")
        with open(path, "wb") as fh:
            fh.write(b"x")
        os.chmod(path, 0)
        res = packager.pack(self.root, self.out)
        self.assertEqual(self.problems_of(res), [("unreadable", "locked.txt")])

    def test_cache_globs_never_hide_symlinks_or_specials(self):
        os.symlink("../../etc/passwd", os.path.join(self.root, "evil__pycache__leak"))
        os.mkfifo(os.path.join(self.root, "weird__pycache__pipe"))
        os.symlink("/tmp", os.path.join(self.root, ".git"))
        res = packager.pack(self.root, self.out)
        self.assertFalse(res.ok)
        self.assertEqual({(p.kind, p.path) for p in res.problems},
                         {("symlink", "evil__pycache__leak"),
                          ("special_file", "weird__pycache__pipe"),
                          ("symlink", ".git")})
        self.assertFalse(os.path.exists(self.out))

    def test_read_pinned_rejects_swapped_inode(self):
        path = os.path.join(self.root, "a.txt")
        with open(path, "wb") as fh:
            fh.write(b"original")
        st = os.lstat(path)
        os.rename(path, path + ".old")  # Keep the original inode allocated.
        with open(path, "wb") as fh:
            fh.write(b"REPLACED")
        replacement = os.lstat(path)
        self.assertEqual(st.st_size, replacement.st_size)
        self.assertNotEqual(st.st_ino, replacement.st_ino)
        root_fd = os.open(self.root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        self.addCleanup(os.close, root_fd)
        with self.assertRaises(OSError) as exc:
            packager._read_pinned(root_fd, "a.txt", st)
        self.assertEqual(exc.exception.errno, errno.ESTALE)

    def test_read_pinned_rejects_growth(self):
        path = os.path.join(self.root, "a.txt")
        with open(path, "wb") as fh:
            fh.write(b"original")
        st = os.lstat(path)
        with open(path, "ab") as fh:
            fh.write(b"GREW")               # same inode, grew past the collected size
        root_fd = os.open(self.root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        self.addCleanup(os.close, root_fd)
        with self.assertRaises(OSError):
            packager._read_pinned(root_fd, "a.txt", st)

    def test_read_pinned_never_blocks_on_fifo(self):
        os.mkfifo(os.path.join(self.root, "pipe"))
        st = os.lstat(os.path.join(self.root, "pipe"))
        root_fd = os.open(self.root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        self.addCleanup(os.close, root_fd)
        with self.assertRaises(OSError):
            call_within(lambda: packager._read_pinned(root_fd, "pipe", st), timeout=5.0)


class DiffGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "ws")
        os.makedirs(self.root)

    def test_risk_rules_flag_dangerous_changes(self):
        make_tree(self.root, {"README.md": b"r", "tests/test_a.py": b"t",
                              "script.sh": b"#!/bin/sh\n"})
        before = diff_gate.manifest(self.root)
        os.chmod(os.path.join(self.root, "script.sh"), 0o755)
        make_tree(self.root, {".git/hooks/post-checkout": (b"#!/bin/sh\nevil\n", 0o755),
                              ".github/workflows/ci.yml": b"jobs: {}",
                              "pyproject.toml": b"[project]"})
        os.remove(os.path.join(self.root, "tests/test_a.py"))
        result = diff_gate.scan(before, diff_gate.manifest(self.root))
        flagged = {(f["path"], f["risk"]) for f in result["flagged"]}
        self.assertIn((".git/hooks/post-checkout", "git_hook"), flagged)
        self.assertIn((".github/workflows/ci.yml", "ci_pipeline"), flagged)
        self.assertIn(("pyproject.toml", "dependency_manifest"), flagged)
        self.assertIn(("script.sh", "new_executable"), flagged)
        self.assertIn(("tests/test_a.py", "deleted_file"), flagged)
        self.assertEqual(result["deleted"], ["tests/test_a.py"])

    def test_permission_only_change_is_flagged(self):
        make_tree(self.root, {"tool.sh": (b"#!/bin/sh\n", 0o755)})
        before = diff_gate.manifest(self.root)
        os.chmod(os.path.join(self.root, "tool.sh"), 0o777)
        result = diff_gate.scan(before, diff_gate.manifest(self.root))
        self.assertEqual([(f["path"], f["risk"]) for f in result["flagged"]],
                         [("tool.sh", "permission_change")])

    def test_caches_and_git_internals_are_skipped(self):
        make_tree(self.root, {"a.txt": b"a", ".venv/lib/x.py": b"v",
                              "pkg/__pycache__/m.pyc": b"p", ".git/objects/aa/bb": b"obj",
                              ".git/HEAD": b"ref: refs/heads/main\n", ".git/index": b"idx"})
        self.assertEqual(diff_gate.manifest(self.root),
                         ({"a.txt": (hashlib.sha256(b"a").hexdigest(), stat.S_IFREG | 0o644)},
                          {}))

    def test_benign_change_is_not_flagged(self):
        make_tree(self.root, {"a.txt": b"a"})
        before = diff_gate.manifest(self.root)
        make_tree(self.root, {"a.txt": b"aa", "new.txt": b"n"})
        result = diff_gate.scan(before, diff_gate.manifest(self.root))
        self.assertEqual(result["flagged"], [])
        self.assertEqual(result["added"], ["new.txt"])
        self.assertEqual(result["modified"], ["a.txt"])

    def test_filename_risk_rules_match_at_any_depth(self):
        make_tree(self.root, {"README.md": b"r"})
        before = diff_gate.manifest(self.root)
        make_tree(self.root, {"tests/conftest.py": b"conf", "docker/Dockerfile": b"FROM",
                              "pkg/pyproject.toml": b"[project]", "config/.env": b"X=1",
                              "scripts/build.mk": b"all:"})
        result = diff_gate.scan(before, diff_gate.manifest(self.root))
        flagged = {(f["path"], f["risk"]) for f in result["flagged"]}
        self.assertIn(("tests/conftest.py", "build_hook"), flagged)
        self.assertIn(("docker/Dockerfile", "build_hook"), flagged)
        self.assertIn(("pkg/pyproject.toml", "dependency_manifest"), flagged)
        self.assertIn(("config/.env", "shell_env"), flagged)
        self.assertIn(("scripts/build.mk", "build_hook"), flagged)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_unreadable_manifest_entry_fails_closed(self):
        make_tree(self.root, {"ok.txt": b"k", "locked.txt": b"l"})
        os.chmod(os.path.join(self.root, "locked.txt"), 0)
        entries, problems = diff_gate.manifest(self.root)
        self.assertEqual(problems, {"locked.txt": "unreadable"})
        self.assertIn("ok.txt", entries)
        result = diff_gate.scan((entries, problems), (entries, problems))
        self.assertEqual(result["unreadable"], ["locked.txt"])
        self.assertIn(("locked.txt", "unreadable"),
                      {(f["path"], f["risk"]) for f in result["flagged"]})


class EndToEnd(unittest.TestCase):
    def test_workspace_to_release(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = os.path.join(tmp.name, "ws")
        make_tree(root, {"app.py": b"print(1)\n", "tests/test_app.py": b"ok\n"})
        before = diff_gate.manifest(root)
        # The agent adds a CI pipeline + dependency manifest and makes app.py executable.
        make_tree(root, {".github/workflows/ci.yml": b"jobs: {}\n",
                         "pyproject.toml": b"[project]\n"})
        os.chmod(os.path.join(root, "app.py"), 0o755)
        result = diff_gate.scan(before, diff_gate.manifest(root))
        self.assertEqual({f["risk"] for f in result["flagged"]},
                         {"ci_pipeline", "dependency_manifest", "new_executable"})
        out_dir = os.path.join(tmp.name, "export")
        os.makedirs(out_dir)
        out_path = os.path.join(out_dir, "artifact.tar")
        packed = packager.pack(root, out_path)
        self.assertTrue(packed.ok, packed.problems)
        inputs = approval.RunInputs(task_id="task-e2e", input_sha256="a" * 64,
                                    diff_findings=tuple(result["flagged"]),
                                    output_sha256=packed.sha256)
        verdict = approval.evaluate(inputs)
        self.assertEqual((verdict.action, verdict.hold_category), ("HOLD", "risk_change"))
        reg = approval.ApprovalRegistry(os.path.join(tmp.name, "registry.jsonl"))
        reg.register(inputs, verdict)
        out = reg.approve("task-e2e", "a" * 64, packed.sha256, out_path, "tatu")
        self.assertTrue(out.ok, out.reason)
        self.assertEqual(out.state, "RELEASED")


class Approval(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.reg_path = os.path.join(tmp.name, "registry.jsonl")
        self.art = os.path.join(tmp.name, "artifact.tar")
        with open(self.art, "wb") as fh:
            fh.write(b"payload")
        self.sha_out = hashlib.sha256(b"payload").hexdigest()
        self.task = "task-1"
        self.in_sha = "a" * 64

    def reg(self, **kw):
        return approval.ApprovalRegistry(self.reg_path, **kw)

    def held_inputs(self, **kw):
        base = dict(task_id=self.task, input_sha256=self.in_sha, output_sha256=self.sha_out)
        base.update(kw)
        return approval.RunInputs(**base)

    def test_telemetry_gap_refuses_manual_approval(self):
        inputs = self.held_inputs(telemetry_complete=False)
        verdict = approval.evaluate(inputs)
        self.assertEqual((verdict.action, verdict.hold_category, verdict.recovery),
                         ("HOLD", "telemetry_gap", "new_attempt"))
        reg = self.reg()
        reg.register(inputs, verdict)
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertFalse(out.ok)
        self.assertEqual(out.reason, "manual_approval_forbidden")
        self.assertEqual(out.recovery, "new_attempt")
        self.assertEqual(reg.state_of(self.task), "PENDING")

    def test_attestation_fail_refuses_manual_approval(self):
        inputs = self.held_inputs(attestation="failed")
        verdict = approval.evaluate(inputs)
        self.assertEqual(verdict.hold_category, "attestation_fail")
        reg = self.reg()
        reg.register(inputs, verdict)
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.reason, out.recovery),
                         (False, "manual_approval_forbidden", "new_attempt"))

    def test_risk_change_release_is_exactly_once(self):
        findings = ({"path": ".github/workflows/ci.yml", "risk": "ci_pipeline",
                     "change": "added"},)
        inputs = self.held_inputs(diff_findings=findings)
        verdict = approval.evaluate(inputs)
        self.assertEqual((verdict.action, verdict.hold_category, verdict.recovery),
                         ("HOLD", "risk_change", "manual_approval"))
        reg = self.reg()
        reg.register(inputs, verdict)
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertTrue(out.ok, out.reason)
        self.assertEqual(out.state, "RELEASED")
        second = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((second.ok, second.reason), (False, "task_already_released"))

    def test_tampered_artifact_refused_then_clean_release(self):
        inputs = self.held_inputs(diff_findings=({"path": "pyproject.toml",
                                                  "risk": "dependency_manifest",
                                                  "change": "added"},))
        reg = self.reg()
        reg.register(inputs, approval.evaluate(inputs))
        with open(self.art, "ab") as fh:
            fh.write(b"tamper")
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.reason), (False, "artifact_changed_since_review"))
        self.assertEqual(reg.state_of(self.task), "PENDING")
        with open(self.art, "wb") as fh:
            fh.write(b"payload")
        self.assertTrue(reg.approve(self.task, self.in_sha, self.sha_out, self.art,
                                    "tatu").ok)

    def test_digest_binding_is_exact(self):
        inputs = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                  "change": "modified"},))
        reg = self.reg()
        reg.register(inputs, approval.evaluate(inputs))
        out = reg.approve(self.task, "b" * 64, self.sha_out, self.art, "tatu")
        self.assertEqual(out.reason, "no_held_export_with_these_hashes")
        out = reg.approve(self.task, self.in_sha, "c" * 64, self.art, "tatu")
        self.assertEqual(out.reason, "no_held_export_with_these_hashes")

    def test_rejected_is_terminal(self):
        reg = self.reg()
        inputs = self.held_inputs()
        reg.register(inputs, approval.evaluate(inputs))
        out = reg.reject(self.task, "human review said no", "tatu")
        self.assertTrue(out.ok)
        self.assertEqual(out.state, "REJECTED")
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.reason), (False, "task_rejected"))
        out = reg.reject(self.task, "again", "tatu")
        self.assertEqual((out.ok, out.reason), (False, "task_rejected"))

    def test_expired_is_terminal_and_ttl_is_enforced(self):
        t0 = 1_000_000.0
        reg = self.reg(ttl_seconds=10, clock=lambda: t0)
        inputs = self.held_inputs()
        reg.register(inputs, approval.evaluate(inputs))
        self.assertEqual(reg.state_of(self.task, now=t0 + 5), "PENDING")
        self.assertEqual(reg.expire_stale(now=t0 + 5), [])
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu",
                          now=t0 + 11)
        self.assertEqual((out.ok, out.reason, out.state), (False, "task_expired", "EXPIRED"))
        self.assertEqual(reg.state_of(self.task, now=t0 + 11), "EXPIRED")
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu",
                          now=t0 + 11)
        self.assertEqual(out.reason, "task_expired")

    def test_unclear_target_and_policy_violation_are_not_approvable(self):
        reg = self.reg()
        no_artifact = approval.RunInputs(task_id="task-2", input_sha256=self.in_sha)
        v2 = approval.evaluate(no_artifact)
        self.assertEqual((v2.hold_category, v2.recovery), ("unclear_target", "operator_triage"))
        reg.register(no_artifact, v2)
        out = reg.approve("task-2", self.in_sha, None, self.art, "tatu")
        self.assertEqual((out.ok, out.reason, out.recovery),
                         (False, "manual_approval_forbidden", "operator_triage"))
        violated = self.held_inputs(task_id="task-3", quarantined=True)
        v3 = approval.evaluate(violated)
        self.assertEqual((v3.hold_category, v3.recovery), ("policy_violation", "close_attempt"))
        reg.register(violated, v3)
        out = reg.approve("task-3", self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.recovery), (False, "close_attempt"))

    def test_priority_quarantine_beats_telemetry_gap(self):
        v = approval.evaluate(self.held_inputs(telemetry_complete=False, quarantined=True))
        self.assertEqual(v.hold_category, "policy_violation")

    def test_ready_for_review_is_approvable(self):
        inputs = self.held_inputs()
        v = approval.evaluate(inputs)
        self.assertEqual((v.action, v.hold_category), ("READY_FOR_REVIEW", "none"))
        reg = self.reg()
        reg.register(inputs, v)
        self.assertTrue(reg.approve(self.task, self.in_sha, self.sha_out, self.art,
                                    "tatu").ok)

    def test_registry_persists_and_is_exactly_once_across_instances(self):
        inputs = self.held_inputs(diff_findings=({"path": "Dockerfile", "risk": "build_hook",
                                                  "change": "added"},))
        reg = self.reg()
        reg.register(inputs, approval.evaluate(inputs))
        self.assertTrue(reg.approve(self.task, self.in_sha, self.sha_out, self.art,
                                    "tatu").ok)
        reg2 = self.reg()
        self.assertEqual(reg2.state_of(self.task), "RELEASED")
        out = reg2.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.reason), (False, "task_already_released"))

    def test_registry_rejects_invalid_ttl(self):
        for bad in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                approval.ApprovalRegistry(self.reg_path, ttl_seconds=bad)

    def test_register_refuses_terminal_tasks(self):
        inputs = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                  "change": "modified"},))
        reg = self.reg()
        reg.register(inputs, approval.evaluate(inputs))
        self.assertTrue(reg.approve(self.task, self.in_sha, self.sha_out, self.art,
                                    "tatu").ok)
        out = reg.register(inputs, approval.evaluate(inputs))
        self.assertEqual((out.ok, out.reason, out.state), (False, "task_released", "RELEASED"))
        reg2 = self.reg()
        inputs2 = self.held_inputs(task_id="task-9")
        reg2.register(inputs2, approval.evaluate(inputs2))
        reg2.reject("task-9", "no", "tatu")
        out = reg2.register(inputs2, approval.evaluate(inputs2))
        self.assertEqual((out.ok, out.reason), (False, "task_rejected"))

    def test_expired_pending_never_overrides_terminal_release(self):
        t = {"now": 1000.0}
        reg = self.reg(ttl_seconds=10, clock=lambda: t["now"])
        first = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                 "change": "modified"},))
        reg.register(first, approval.evaluate(first))
        second = self.held_inputs(output_sha256="b" * 64,
                                  diff_findings=({"path": "Dockerfile", "risk": "build_hook",
                                                  "change": "added"},))
        reg.register(second, approval.evaluate(second))
        t["now"] = 1001.0
        self.assertTrue(reg.approve(self.task, self.in_sha, self.sha_out, self.art,
                                    "tatu").ok)
        t["now"] = 1020.0     # both PENDING rows are now past TTL
        self.assertEqual(reg.state_of(self.task), "RELEASED")
        out = reg.approve(self.task, self.in_sha, "b" * 64, self.art, "tatu")
        self.assertEqual((out.ok, out.reason), (False, "task_already_released"))

    def test_revived_attempt_after_expiry_is_still_approvable(self):
        t = {"now": 1000.0}
        reg = self.reg(ttl_seconds=10, clock=lambda: t["now"])
        inputs = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                  "change": "modified"},))
        reg.register(inputs, approval.evaluate(inputs))
        t["now"] = 1011.0
        self.assertEqual(reg.expire_stale(), [self.task])
        t["now"] = 1020.0
        reg.register(inputs, approval.evaluate(inputs))     # new attempt, same task
        t["now"] = 1025.0
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertTrue(out.ok, out.reason)
        self.assertEqual(out.state, "RELEASED")

    def test_expired_attempt_never_resurrects_after_new_registration(self):
        t = {"now": 1000.0}
        reg = self.reg(ttl_seconds=10, clock=lambda: t["now"])
        first = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                 "change": "modified"},))   # risk_change
        reg.register(first, approval.evaluate(first))
        t["now"] = 1020.0                                   # attempt 1 now past TTL
        second = self.held_inputs(output_sha256="b" * 64, quarantined=True)  # policy_violation
        reg.register(second, approval.evaluate(second))
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertFalse(out.ok)
        self.assertEqual(out.reason, "no_held_export_with_these_hashes")
        self.assertEqual(reg.state_of(self.task), "PENDING")   # attempt 2 still live

    def test_reject_persists_reason(self):
        reg = self.reg()
        inputs = self.held_inputs()
        reg.register(inputs, approval.evaluate(inputs))
        self.assertTrue(reg.reject(self.task, "looks like exfiltration", "tatu").ok)
        with open(self.reg_path, encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        rejected = [r for r in rows if r["state"] == "REJECTED"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["reasons"], ["looks like exfiltration"])

    def test_sha256_file_refuses_symlinked_artifact(self):
        inputs = self.held_inputs(diff_findings=({"path": "Makefile", "risk": "build_hook",
                                                  "change": "modified"},))
        reg = self.reg()
        reg.register(inputs, approval.evaluate(inputs))
        real = os.path.join(os.path.dirname(self.art), "real.tar")
        os.replace(self.art, real)
        os.symlink(real, self.art)
        out = reg.approve(self.task, self.in_sha, self.sha_out, self.art, "tatu")
        self.assertEqual((out.ok, out.reason), (False, "artifact_changed_since_review"))

    def test_registry_refuses_symlinked_path(self):
        target = os.path.join(os.path.dirname(self.art), "elsewhere.jsonl")
        with open(target, "wb") as fh:
            fh.write(b"")
        os.symlink(target, self.reg_path)
        with self.assertRaises(OSError):
            self.reg().register(self.held_inputs(), approval.evaluate(self.held_inputs()))
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), b"")

    def test_bool_exit_code_is_rejected(self):
        for bad in (True, 1.5, "1"):
            v = approval.evaluate(self.held_inputs(exit_code=bad))
            self.assertEqual(v.hold_category, "policy_violation")
        v = approval.evaluate(self.held_inputs(exit_code=True))
        self.assertIn("exit_code:True", v.reasons)