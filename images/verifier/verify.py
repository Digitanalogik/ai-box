#!/usr/bin/env python3
"""Independent networkless test verifier for frozen workspace snapshots (M1.4c / M3.1).

Copies a frozen read-only workspace snapshot (/workspace_ro) into a private 0700
temporary directory using a dirfd-pinned O_NOFOLLOW walk, rejecting symlinks,
hard links, special files, ambiguous filenames, and oversized trees before any
test process is started (I8). Runs the configured test runner (unittest or
pytest) in an isolated subprocess with a sanitized environment and strict
process-group timeout, and emits a structured JSON verdict independent of agent
stdout (I2).

Standard library only.
"""
import argparse
from dataclasses import dataclass
import json
import math
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid

RUNNERS = ("unittest", "pytest")
IGNORE_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"})

DEFAULT_WORKSPACE = "/workspace_ro"
DEFAULT_RUNNER = "unittest"
DEFAULT_PATTERN = "test*.py"
DEFAULT_TIMEOUT_S = 60.0
DEFAULT_MAX_OUTPUT_BYTES = 32_768
MAX_EXCERPT_CHARS = 1024
COPY_CHUNK_BYTES = 1 << 18

# Isolated subprocess runners: stdlib unittest / installed pytest is imported
# BEFORE cwd is appended to sys.path, preventing workspace files such as
# unittest.py or pytest.py from shadowing the test runner.
_UNITTEST_RUNNER_CODE = (
    "import os, sys, unittest\n"
    "target, pattern = sys.argv[1], sys.argv[2]\n"
    "loader = unittest.defaultTestLoader\n"
    "runner = unittest.TextTestRunner(verbosity=2)\n"
    "cwd = os.path.abspath(os.getcwd())\n"
    "sys.path.append(cwd)\n"
    "if os.path.isfile(target):\n"
    "    start_dir = os.path.dirname(target) or '.'\n"
    "    pat = os.path.basename(target)\n"
    "else:\n"
    "    start_dir = target\n"
    "    pat = pattern\n"
    "suite = loader.discover(start_dir=start_dir, pattern=pat, top_level_dir=cwd)\n"
    "if suite.countTestCases() == 0:\n"
    "    sys.stderr.write('verifier: 0 tests discovered\\n')\n"
    "    raise SystemExit(5)\n"
    "result = runner.run(suite)\n"
    "if result.testsRun == 0:\n"
    "    sys.stderr.write('verifier: 0 tests executed\\n')\n"
    "    raise SystemExit(5)\n"
    "raise SystemExit(0 if result.wasSuccessful() else 1)\n"
)

_PYTEST_RUNNER_CODE = (
    "import os, sys\n"
    "target, cache_dir, basetemp = sys.argv[1], sys.argv[2], sys.argv[3]\n"
    "try:\n"
    "    import pytest\n"
    "except ImportError:\n"
    "    sys.stderr.write('verifier: pytest is not installed\\n')\n"
    "    raise SystemExit(3)\n"
    "sys.path.append(os.getcwd())\n"
    "raise SystemExit(pytest.main(['-q', '--basetemp', basetemp, '-o', f'cache_dir={cache_dir}', target]))\n"
)


@dataclass(frozen=True)
class CopyLimits:
    """Hard bounds on the snapshot copy into private /tmp (fail closed on breach)."""
    max_file_bytes: int = 10_000_000
    max_files: int = 5_000
    max_total_bytes: int = 100_000_000
    max_depth: int = 64

    def __post_init__(self):
        for name, value in (
            ("max_file_bytes", self.max_file_bytes),
            ("max_files", self.max_files),
            ("max_total_bytes", self.max_total_bytes),
            ("max_depth", self.max_depth),
        ):
            if type(value) is not int or value < 1:
                raise ValueError(f"invalid copy limit {name}")


@dataclass(frozen=True)
class SnapshotProblem:
    kind: str
    path: str


@dataclass(frozen=True)
class CopyResult:
    files: int
    bytes: int
    problems: tuple[SnapshotProblem, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def _display(raw: bytes) -> str:
    return raw.decode("utf-8", "backslashreplace")


def _safe_component(raw: bytes) -> str | None:
    """Accept only unambiguous UTF-8 path components (matching export.packager)."""
    try:
        name = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not name or name in (".", "..") or "\\" in name or "/" in name:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        return None
    return name if name == name.strip() else None


def _validate_rel_path(rel_path: str, label: str) -> str:
    if type(rel_path) is not str or not rel_path:
        raise ValueError(f"{label} must be a non-empty relative path")
    if rel_path.startswith("/") or "\\" in rel_path or "\x00" in rel_path:
        raise ValueError(f"{label} must be a clean relative path")
    parts = rel_path.split("/")
    for part in parts:
        if _safe_component(part.encode("utf-8")) is None:
            raise ValueError(f"{label} contains unsafe path component: {rel_path!r}")
    return "/".join(parts)


def _validate_pattern(pattern: str) -> str:
    if type(pattern) is not str or not pattern:
        raise ValueError("pattern must be a non-empty string")
    if "/" in pattern or "\\" in pattern or "\x00" in pattern or pattern in (".", ".."):
        raise ValueError("pattern must be a filename glob without path separators")
    return pattern


def _validate_timeout(timeout_s) -> float:
    if type(timeout_s) not in (int, float) or type(timeout_s) is bool:
        raise ValueError("timeout_s must be a finite positive number")
    if not math.isfinite(timeout_s) or not 0 < timeout_s <= 3600:
        raise ValueError("timeout_s must be in (0, 3600]")
    return float(timeout_s)


def _copy_regular_pinned(
    src_dir_fd: int,
    dst_dir_fd: int,
    name: str,
    st: os.stat_result,
) -> int:
    """Copy a single regular file using dirfd-pinned O_NOFOLLOW opens."""
    src_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=src_dir_fd)
    try:
        now = os.fstat(src_fd)
        if (
            not stat.S_ISREG(now.st_mode)
            or now.st_nlink != 1
            or (now.st_dev, now.st_ino, now.st_mode, now.st_size)
            != (st.st_dev, st.st_ino, st.st_mode, st.st_size)
        ):
            raise OSError("source file changed or failed identity recheck")
        dst_fd = os.open(
            name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=dst_dir_fd,
        )
        try:
            got = 0
            while got < now.st_size:
                chunk = os.read(src_fd, min(COPY_CHUNK_BYTES, now.st_size - got))
                if not chunk:
                    raise OSError("short read while copying snapshot file")
                view = memoryview(chunk)
                written = 0
                while written < len(chunk):
                    n = os.write(dst_fd, view[written:])
                    if n <= 0:
                        raise OSError("short write while copying snapshot file")
                    written += n
                got += len(chunk)
            if os.read(src_fd, 1):
                raise OSError("source file grew during copy")
            return got
        finally:
            os.close(dst_fd)
    finally:
        os.close(src_fd)


def safe_copy_tree(
    src_root: str,
    dst_root: str,
    *,
    limits: CopyLimits = CopyLimits(),
    ignore_dirs: frozenset[str] = IGNORE_DIRS,
) -> CopyResult:
    """Copy src_root into dst_root via dirfd-pinned O_NOFOLLOW walk (I8).

    Rejects symlinks (including at src_root itself or named after ignored dirs),
    hard links, FIFOs/sockets/devices, ambiguous filenames, unreadable entries,
    and limit breaches. Never follows a symlink and never opens special files.
    """
    problems: list[SnapshotProblem] = []
    try:
        src_st = os.lstat(src_root)
    except OSError:
        return CopyResult(0, 0, (SnapshotProblem("unreadable", "."),))
    if stat.S_ISLNK(src_st.st_mode):
        return CopyResult(0, 0, (SnapshotProblem("symlink", "."),))
    if not stat.S_ISDIR(src_st.st_mode):
        return CopyResult(0, 0, (SnapshotProblem("not_a_directory", "."),))

    try:
        src_root_fd = os.open(src_root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    except OSError:
        return CopyResult(0, 0, (SnapshotProblem("unreadable", "."),))

    try:
        dst_root_fd = os.open(dst_root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    except OSError:
        os.close(src_root_fd)
        return CopyResult(0, 0, (SnapshotProblem("destination_unwritable", "."),))

    files_copied = 0
    bytes_copied = 0
    too_many_recorded = False
    too_large_recorded = False
    opened_fds: set[int] = set()
    stack: list[tuple[int, int, str, int, bool]] = [(src_root_fd, dst_root_fd, "", 0, False)]

    try:
        while stack:
            src_dir_fd, dst_dir_fd, prefix, depth, owns_fds = stack.pop()
            try:
                try:
                    with os.scandir(src_dir_fd) as it:
                        entries = sorted(it, key=lambda e: e.name)
                except OSError:
                    problems.append(SnapshotProblem("unreadable", prefix.rstrip("/") or "."))
                    continue

                for entry in entries:
                    raw = os.fsencode(entry.name)
                    name = _safe_component(raw)
                    if name is None:
                        problems.append(SnapshotProblem("ambiguous_path", prefix + _display(raw)))
                        continue
                    rel = prefix + name
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        problems.append(SnapshotProblem("unreadable", rel))
                        continue

                    # Reject symlinks BEFORE ignore_dirs so a symlink named .git or
                    # __pycache__ can never bypass snapshot validation.
                    if stat.S_ISLNK(st.st_mode):
                        problems.append(SnapshotProblem("symlink", rel))
                    elif stat.S_ISDIR(st.st_mode):
                        if name in ignore_dirs:
                            continue
                        if depth + 1 > limits.max_depth:
                            problems.append(SnapshotProblem("max_depth_exceeded", rel))
                            continue
                        try:
                            src_sub = os.open(
                                name,
                                os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                                dir_fd=src_dir_fd,
                            )
                        except OSError:
                            problems.append(SnapshotProblem("unreadable", rel))
                            continue
                        try:
                            os.mkdir(name, 0o700, dir_fd=dst_dir_fd)
                            dst_sub = os.open(
                                name,
                                os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                                dir_fd=dst_dir_fd,
                            )
                        except OSError:
                            os.close(src_sub)
                            problems.append(SnapshotProblem("unreadable", rel))
                            continue
                        opened_fds.add(src_sub)
                        opened_fds.add(dst_sub)
                        stack.append((src_sub, dst_sub, rel + "/", depth + 1, True))
                    elif stat.S_ISREG(st.st_mode):
                        if st.st_nlink > 1:
                            problems.append(SnapshotProblem("hard_link", rel))
                            continue
                        if st.st_size > limits.max_file_bytes:
                            problems.append(SnapshotProblem("file_too_large", rel))
                            continue
                        if files_copied + 1 > limits.max_files:
                            if not too_many_recorded:
                                problems.append(SnapshotProblem("too_many_files", rel))
                                too_many_recorded = True
                            continue
                        if bytes_copied + st.st_size > limits.max_total_bytes:
                            if not too_large_recorded:
                                problems.append(SnapshotProblem("workspace_too_large", rel))
                                too_large_recorded = True
                            continue
                        try:
                            copied = _copy_regular_pinned(src_dir_fd, dst_dir_fd, name, st)
                        except OSError:
                            problems.append(SnapshotProblem("unreadable", rel))
                            continue
                        files_copied += 1
                        bytes_copied += copied
                    else:
                        # FIFOs, Unix sockets, block/char devices: rejected without opening.
                        problems.append(SnapshotProblem("special_file", rel))
            finally:
                if owns_fds:
                    for fd in (src_dir_fd, dst_dir_fd):
                        if fd in opened_fds:
                            opened_fds.remove(fd)
                            os.close(fd)
    finally:
        for fd in list(opened_fds):
            os.close(fd)
        os.close(dst_root_fd)
        os.close(src_root_fd)

    problems.sort(key=lambda p: (p.path, p.kind))
    return CopyResult(files_copied, bytes_copied, tuple(problems))


def _drain_stream(stream, limit: int, out_box: dict, key: str) -> None:
    """Drain a pipe while capping retained memory to limit bytes."""
    kept = bytearray()
    truncated = False
    try:
        while True:
            chunk = stream.read(4096)
            if not chunk:
                break
            rem = limit - len(kept)
            if rem > 0:
                kept.extend(chunk[:rem])
                if len(chunk) > rem:
                    truncated = True
            else:
                truncated = True
    except OSError:
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass
    out_box[key] = bytes(kept)
    out_box[key + "_truncated"] = truncated


def _run_isolated_subprocess(
    cmd: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout_s: float,
    max_output_bytes: int,
) -> tuple[int, bool, str, bool]:
    """Execute cmd in a new process group with bounded output capture and SIGKILL on timeout."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    box: dict = {}
    t_out = threading.Thread(
        target=_drain_stream, args=(proc.stdout, max_output_bytes, box, "stdout"), daemon=True
    )
    t_err = threading.Thread(
        target=_drain_stream, args=(proc.stderr, max_output_bytes, box, "stderr"), daemon=True
    )
    t_out.start()
    t_err.start()

    timed_out = False
    try:
        exit_code = proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            pass
        exit_code = 124
    finally:
        t_out.join(timeout=2.0)
        t_err.join(timeout=2.0)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                try:
                    pipe.close()
                except OSError:
                    pass

    raw_out = box.get("stdout", b"")
    raw_err = box.get("stderr", b"")
    truncated = bool(box.get("stdout_truncated") or box.get("stderr_truncated"))
    combined = (raw_out + (b"\n" if raw_out and raw_err else b"") + raw_err).decode("utf-8", "replace")
    if len(combined) > MAX_EXCERPT_CHARS:
        combined = combined[:MAX_EXCERPT_CHARS]
        truncated = True
    return exit_code, timed_out, combined, truncated


def _write_json_atomic(path: str, payload: dict) -> None:
    """Atomically write JSON verdict without following symlink destinations."""
    target = os.path.abspath(path)
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        pass
    else:
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise ValueError("output_json target must not be a symlink or special file")

    directory = os.path.dirname(target)
    data = (json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    tmp = os.path.join(directory, f".verifier-{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
    dfd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _cleanup_tempdir(root: str) -> None:
    """Remove private verifier tempdir even if untrusted tests chmodded subdirs 0o000.

    Never follows symlinks when restoring directory permissions.
    """
    if not os.path.lexists(root):
        return
    try:
        shutil.rmtree(root)
        return
    except OSError:
        pass
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            st = os.lstat(cur)
        except OSError:
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        try:
            os.chmod(cur, 0o700)
        except OSError:
            pass
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        est = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(est.st_mode):
                        stack.append(entry.path)
        except OSError:
            pass
    shutil.rmtree(root, ignore_errors=True)


def verify_workspace(
    workspace: str,
    *,
    runner: str = DEFAULT_RUNNER,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    pattern: str = DEFAULT_PATTERN,
    test_path: str | None = None,
    baseline_tests: str | None = None,
    baseline_dest: str = "tests",
    limits: CopyLimits = CopyLimits(),
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> dict:
    """Safely snapshot-copy workspace into private tmpdir and run independent tests."""
    if runner not in RUNNERS:
        raise ValueError(f"unsupported runner {runner!r}; expected one of {', '.join(RUNNERS)}")
    timeout_val = _validate_timeout(timeout_s)
    pattern_val = _validate_pattern(pattern)
    rel_test_path = _validate_rel_path(test_path, "test_path") if test_path is not None else None
    rel_baseline_dest = _validate_rel_path(baseline_dest, "baseline_dest") if baseline_tests is not None else None
    if type(max_output_bytes) is not int or max_output_bytes < 256:
        raise ValueError("max_output_bytes must be an int >= 256")

    t0 = time.monotonic()

    def _elapsed_ms() -> int:
        return max(0, int((time.monotonic() - t0) * 1000))

    tmp_root = tempfile.mkdtemp(prefix="sbx-verify-")
    try:
        os.chmod(tmp_root, 0o700)
        work_dir = os.path.join(tmp_root, "work")
        sub_home = os.path.join(tmp_root, "home")
        sub_tmp = os.path.join(tmp_root, "tmp")
        cache_dir = os.path.join(tmp_root, "pytest-cache")
        basetemp = os.path.join(tmp_root, "pytest-tmp")
        for d in (work_dir, sub_home, sub_tmp, cache_dir, basetemp):
            os.mkdir(d, 0o700)

        copy_res = safe_copy_tree(workspace, work_dir, limits=limits)
        if not copy_res.ok:
            probs = [{"kind": p.kind, "path": p.path} for p in copy_res.problems]
            kinds = ", ".join(sorted({p.kind for p in copy_res.problems}))
            return {
                "schema": "sandbox.verifier.v1",
                "source": "independent-verifier",
                "passed": False,
                "exit_code": 2,
                "timed_out": False,
                "duration_ms": _elapsed_ms(),
                "runner": runner,
                "files_copied": copy_res.files,
                "bytes_copied": copy_res.bytes,
                "snapshot_problems": probs,
                "summary": f"snapshot rejected ({len(probs)} problem(s): {kinds})",
                "output_excerpt": "",
                "output_truncated": False,
            }

        if baseline_tests is not None and rel_baseline_dest is not None:
            dest_full = os.path.join(work_dir, rel_baseline_dest)
            # Clear any agent-supplied file or directory blocking baseline_dest inside
            # our private temp copy (never touches the read-only source snapshot).
            cur = work_dir
            for part in rel_baseline_dest.split("/"):
                cur = os.path.join(cur, part)
                if os.path.lexists(cur):
                    st_cur = os.lstat(cur)
                    if not stat.S_ISDIR(st_cur.st_mode):
                        os.unlink(cur)
                        break
            if os.path.lexists(dest_full):
                shutil.rmtree(dest_full)
            os.makedirs(dest_full, mode=0o700, exist_ok=True)
            base_res = safe_copy_tree(baseline_tests, dest_full, limits=limits)
            if not base_res.ok:
                probs = [{"kind": p.kind, "path": f"{rel_baseline_dest}/{p.path}"} for p in base_res.problems]
                kinds = ", ".join(sorted({p.kind for p in base_res.problems}))
                return {
                    "schema": "sandbox.verifier.v1",
                    "source": "independent-verifier",
                    "passed": False,
                    "exit_code": 2,
                    "timed_out": False,
                    "duration_ms": _elapsed_ms(),
                    "runner": runner,
                    "files_copied": copy_res.files,
                    "bytes_copied": copy_res.bytes,
                    "snapshot_problems": probs,
                    "summary": f"baseline tests rejected ({len(probs)} problem(s): {kinds})",
                    "output_excerpt": "",
                    "output_truncated": False,
                }

        target = "."
        if rel_test_path is not None:
            candidate = os.path.join(work_dir, rel_test_path)
            if not os.path.exists(candidate):
                return {
                    "schema": "sandbox.verifier.v1",
                    "source": "independent-verifier",
                    "passed": False,
                    "exit_code": 2,
                    "timed_out": False,
                    "duration_ms": _elapsed_ms(),
                    "runner": runner,
                    "files_copied": copy_res.files,
                    "bytes_copied": copy_res.bytes,
                    "snapshot_problems": [{"kind": "missing_test_path", "path": rel_test_path}],
                    "summary": f"test_path not found in workspace: {rel_test_path}",
                    "output_excerpt": "",
                    "output_truncated": False,
                }
            target = rel_test_path

        if runner == "unittest":
            cmd = [sys.executable, "-B", "-I", "-c", _UNITTEST_RUNNER_CODE, target, pattern_val]
        else:
            cmd = [sys.executable, "-B", "-I", "-c", _PYTEST_RUNNER_CODE, target, cache_dir, basetemp]

        safe_env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": sub_home,
            "TMPDIR": sub_tmp,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "AWS_EC2_METADATA_DISABLED": "true",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        }

        exit_code, timed_out, excerpt, truncated = _run_isolated_subprocess(
            cmd,
            cwd=work_dir,
            env=safe_env,
            timeout_s=timeout_val,
            max_output_bytes=max_output_bytes,
        )
        duration_ms = _elapsed_ms()
        passed = (not timed_out) and (exit_code == 0)

        if timed_out:
            summary = f"timed out after {timeout_val:g}s"
        elif passed:
            summary = f"passed ({runner}, exit_code=0, {duration_ms}ms)"
        elif exit_code == 5:
            summary = f"no tests discovered ({runner}, exit_code=5)"
        else:
            summary = f"failed ({runner}, exit_code={exit_code}, {duration_ms}ms)"

        return {
            "schema": "sandbox.verifier.v1",
            "source": "independent-verifier",
            "passed": passed,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "duration_ms": duration_ms,
            "runner": runner,
            "files_copied": copy_res.files,
            "bytes_copied": copy_res.bytes,
            "snapshot_problems": [],
            "summary": summary,
            "output_excerpt": excerpt,
            "output_truncated": truncated,
        }
    finally:
        _cleanup_tempdir(tmp_root)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Networkless Independent Test Verifier for frozen workspace snapshots."
    )
    parser.add_argument(
        "--workspace",
        default=os.environ.get("SANDBOX_VERIFIER_WORKSPACE", DEFAULT_WORKSPACE),
        help="Read-only workspace snapshot directory (default: /workspace_ro).",
    )
    parser.add_argument(
        "--runner",
        default=os.environ.get("SANDBOX_VERIFIER_RUNNER", DEFAULT_RUNNER),
        choices=RUNNERS,
        help="Test runner to execute inside isolated temp copy (unittest or pytest).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("SANDBOX_VERIFIER_TIMEOUT", str(DEFAULT_TIMEOUT_S))),
        help="Hard timeout in seconds for the test suite (default: 60).",
    )
    parser.add_argument(
        "--pattern",
        default=DEFAULT_PATTERN,
        help="Filename discovery pattern for unittest (default: test*.py).",
    )
    parser.add_argument(
        "--test-path",
        default=None,
        help="Optional workspace-relative test directory or file.",
    )
    parser.add_argument(
        "--baseline-tests",
        default=None,
        help="Optional trusted baseline test directory overlaid before execution.",
    )
    parser.add_argument(
        "--baseline-dest",
        default="tests",
        help="Workspace-relative destination directory for --baseline-tests (default: tests).",
    )
    parser.add_argument(
        "--max-file-bytes",
        type=int,
        default=CopyLimits.max_file_bytes,
        help="Maximum bytes per copied file.",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=CopyLimits.max_files,
        help="Maximum total files copied from snapshot.",
    )
    parser.add_argument(
        "--max-total-bytes",
        type=int,
        default=CopyLimits.max_total_bytes,
        help="Maximum total bytes copied from snapshot.",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional path to atomically write the JSON verdict.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parse_args(argv)
        limits = CopyLimits(
            max_file_bytes=args.max_file_bytes,
            max_files=args.max_files,
            max_total_bytes=args.max_total_bytes,
        )
        verdict = verify_workspace(
            args.workspace,
            runner=args.runner,
            timeout_s=args.timeout,
            pattern=args.pattern,
            test_path=args.test_path,
            baseline_tests=args.baseline_tests,
            baseline_dest=args.baseline_dest,
            limits=limits,
        )
        if args.output_json:
            _write_json_atomic(args.output_json, verdict)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:
        verdict = {
            "schema": "sandbox.verifier.v1",
            "source": "independent-verifier",
            "passed": False,
            "exit_code": 2,
            "timed_out": False,
            "duration_ms": 0,
            "runner": DEFAULT_RUNNER,
            "files_copied": 0,
            "bytes_copied": 0,
            "snapshot_problems": [],
            "summary": f"verifier error: {type(exc).__name__}: {exc}",
            "output_excerpt": "",
            "output_truncated": False,
        }
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    return 0 if verdict.get("passed") else (verdict.get("exit_code") or 1)


if __name__ == "__main__":
    raise SystemExit(main())
