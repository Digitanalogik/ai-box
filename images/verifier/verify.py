#!/usr/bin/env python3
"""Independent networkless test verifier for frozen workspace snapshots (M1.4c / M3.1).

Copies a frozen read-only workspace snapshot (/workspace_ro) into a private 0700
temporary directory using a dirfd-pinned O_NOFOLLOW walk, rejecting symlinks,
hard links, special files, ambiguous filenames, and oversized trees before any
test process is started (I8). Runs the configured test runner (unittest or
pytest) in an isolated subprocess with a sanitized environment and strict
process-group timeout, and emits a structured JSON verdict independent of agent
stdout (I2).

With --probe it decides nothing: it runs each function of a trusted probe beside the
agent's code and reports what came back. orchestrator/judge.py compares that with values
that never enter this container (P2.7).

Standard library only.
"""
import argparse
import ctypes
from dataclasses import dataclass
import json
import math
import os
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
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
MAX_OBSERVATION_BYTES = 256 * 1024
PROBE_EXIT = 10  # The probe ran to its end. No crash of Python and no signal gives this status.
COPY_CHUNK_BYTES = 1 << 18

# Isolated subprocess runners: stdlib unittest / installed pytest is imported
# BEFORE cwd is appended to sys.path, preventing workspace files such as
# unittest.py or pytest.py from shadowing the test runner.
# For directory targets, discovery explicitly walks non-package subdirectories
# (lacking __init__.py) as well as packages so trusted baseline suites cannot
# be silently omitted (IMG-1).
_VERIFIER_ISOLATION = "in-process-python-sut-agent-influenceable"

_UNITTEST_RUNNER_CODE = (
    "def _run():\n"
    "    import os, sys, unittest\n"
    "    target, pattern = sys.argv[1], sys.argv[2]\n"
    "    tok_fd, done_fd = int(sys.argv[3]), int(sys.argv[4])\n"
    "    sys.argv[3:] = []\n"
    "    done_tok = os.read(tok_fd, 64)\n"
    "    os.close(tok_fd)\n"
    "    orig_tc = {k: unittest.TestCase.__dict__[k] for k in unittest.TestCase.__dict__ "
    "if k.startswith('assert') or k in ('fail', 'skipTest', 'run', '__call__')}\n"
    "    orig_tr = {k: unittest.TestResult.__dict__[k] for k in ('addFailure', 'addError', 'wasSuccessful')}\n"
    "    orig_ts_run = unittest.TestSuite.run\n"
    "    def guard_ok():\n"
    "        if (any(unittest.TestCase.__dict__.get(k) is not v for k, v in orig_tc.items())\n"
    "                or any(unittest.TestResult.__dict__.get(k) is not v for k, v in orig_tr.items())\n"
    "                or unittest.TestSuite.run is not orig_ts_run):\n"
    "            return False\n"
    "        stack = list(unittest.TestCase.__subclasses__())\n"
    "        while stack:\n"
    "            sub = stack.pop()\n"
    "            stack.extend(sub.__subclasses__())\n"
    "            if not (sub.__module__ or '').startswith('unittest.') and any(k in sub.__dict__ and sub.__dict__[k] is not v for k, v in orig_tc.items()):\n"
    "                return False\n"
    "        return True\n"
    "    runner = unittest.TextTestRunner(verbosity=2)\n"
    "    cwd = os.path.abspath(os.getcwd())\n"
    "    sys.path.append(cwd)\n"
    "    target_abs = os.path.abspath(target)\n"
    "    def can_use_cwd(dir_abs):\n"
    "        cur = dir_abs\n"
    "        while cur != cwd:\n"
    "            if not os.path.isfile(os.path.join(cur, '__init__.py')):\n"
    "                return False\n"
    "            parent = os.path.dirname(cur)\n"
    "            if parent == cur:\n"
    "                return False\n"
    "            cur = parent\n"
    "        return True\n"
    "    if os.path.isfile(target_abs):\n"
    "        start_dir = os.path.dirname(target_abs) or cwd\n"
    "        pat = os.path.basename(target_abs)\n"
    "        top_dir = cwd if can_use_cwd(start_dir) else start_dir\n"
    "        if top_dir not in sys.path:\n"
    "            sys.path.append(top_dir)\n"
    "        suite = unittest.TestLoader().discover(start_dir=start_dir, pattern=pat, top_level_dir=top_dir)\n"
    "    else:\n"
    "        suite = unittest.TestSuite()\n"
    "        for root, dirs, _files in sorted(os.walk(target_abs, followlinks=False)):\n"
    "            dirs.sort()\n"
    "            root_abs = os.path.abspath(root)\n"
    "            has_init = os.path.isfile(os.path.join(root_abs, '__init__.py'))\n"
    "            if root_abs != target_abs and has_init:\n"
    "                continue\n"
    "            top_dir = (cwd if can_use_cwd(root_abs) else root_abs) if root_abs == target_abs else root_abs\n"
    "            if top_dir not in sys.path:\n"
    "                sys.path.append(top_dir)\n"
    "            suite.addTests(unittest.TestLoader().discover(start_dir=root_abs, pattern=pattern, top_level_dir=top_dir))\n"
    "    if not guard_ok():\n"
    "        sys.stderr.write('verifier: unittest TestCase assertion guard tripped\\n')\n"
    "        raise SystemExit(6)\n"
    "    expected = suite.countTestCases()\n"
    "    if expected == 0:\n"
    "        sys.stderr.write('verifier: 0 tests discovered\\n')\n"
    "        raise SystemExit(5)\n"
    "    result = runner.run(suite)\n"
    "    if not guard_ok() or (not result.skipped and result.testsRun < expected):\n"
    "        sys.stderr.write('verifier: unittest TestCase assertion guard tripped\\n')\n"
    "        raise SystemExit(6)\n"
    "    if result.testsRun == 0:\n"
    "        sys.stderr.write('verifier: 0 tests executed\\n')\n"
    "        raise SystemExit(5)\n"
    "    if result.wasSuccessful():\n"
    "        os.write(done_fd, done_tok)\n"
    "        os.close(done_fd)\n"
    "        raise SystemExit(0)\n"
    "    raise SystemExit(1)\n"
    "_run()\n"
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


# Runs one function of the probe in a process of its own. Tuples, lists and dicts are tagged, so that they stay different.
_PROBE_RUNNER_CODE = """
import json, os, sys
path, name, target = sys.argv[1:4]
sys.argv[1:] = []
def plain(value):
    if isinstance(value, (tuple, list)):
        return ['tuple' if isinstance(value, tuple) else 'list', [plain(item) for item in value]]
    if isinstance(value, dict):
        return ['dict', [[plain(key), plain(item)] for key, item in value.items()]]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return f'{type(value).__name__} object'
def outcome(call, *args):
    try:
        return 'returned', call(*args)
    except Exception as exc:
        return 'raised', [kind.__name__ for kind in type(exc).__mro__]
with open(path, encoding='utf-8') as stream:
    code = compile(stream.read(), 'probe.py', 'exec')
sys.path.append(os.getcwd())
scope = {'__name__': 'probe', 'outcome': outcome}
exec(code, scope)
result = json.dumps(plain(scope[name]()))
with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'w', encoding='ascii') as stream:
    stream.write(result)
"""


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


_FORBIDDEN_UNICODE = frozenset({
    "\u061c", "\u200b", "\u200c", "\u200d", "\u200e", "\u200f",
    "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\u2060", "\u2066", "\u2067", "\u2068", "\u2069", "\ufeff",
})


def _safe_component(raw: bytes) -> str | None:
    """Accept only unambiguous UTF-8 path components (matching export.packager)."""
    try:
        name = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not name or name in (".", "..") or "\\" in name or "/" in name:
        return None
    if any(ord(c) < 32 or 0x7F <= ord(c) <= 0x9F or c in _FORBIDDEN_UNICODE for c in name):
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


def _pgrp_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _kill_pgrp_and_verify(proc: subprocess.Popen, pgid: int, grace_s: float = 0.25) -> bool:
    """SIGKILL proc's process group, reap proc, and verify no group members remain."""
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass

    teardown_deadline = time.monotonic() + grace_s
    if proc.poll() is None:
        rem = max(0.01, teardown_deadline - time.monotonic())
        try:
            proc.wait(timeout=rem)
        except subprocess.TimeoutExpired:
            return False

    while _pgrp_alive(pgid):
        if time.monotonic() >= teardown_deadline:
            return False
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            return True
        except OSError:
            pass
        time.sleep(0.01)
    return True


def _drain_selector_until(
    sel: selectors.BaseSelector,
    bufs: dict[str, bytearray],
    trunc: dict[str, bool],
    max_output_bytes: int,
    until: float,
) -> None:
    """Drain ready pipes until EOF or until monotonic deadline."""
    while sel.get_map():
        rem = until - time.monotonic()
        if rem <= 0:
            return
        events = sel.select(timeout=min(rem, 0.02))
        if not events:
            continue
        for key, _mask in events:
            name = key.data
            try:
                chunk = os.read(key.fd, 4096)
            except BlockingIOError:
                continue
            except OSError:
                chunk = b""
            if not chunk:
                sel.unregister(key.fileobj)
                try:
                    key.fileobj.close()
                except OSError:
                    pass
                continue
            buf = bufs[name]
            cap_rem = max_output_bytes - len(buf)
            if cap_rem > 0:
                buf.extend(chunk[:cap_rem])
                if len(chunk) > cap_rem:
                    trunc[name] = True
            else:
                trunc[name] = True


def _run_isolated_subprocess(
    cmd: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    deadline: float,
    max_output_bytes: int,
    pass_fds: tuple[int, ...] = (),
) -> tuple[int, bool, bool, str, bool]:
    """Execute cmd in a new process group under a single deadline covering
    descendants, output pipe draining, and process-group teardown (IMG-2).

    Returns (exit_code, timed_out, teardown_incomplete, excerpt, truncated).
    """
    if deadline - time.monotonic() <= 0:
        return 124, True, False, "", False

    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        pass_fds=pass_fds,
    )
    pgid = proc.pid
    bufs = {"stdout": bytearray(), "stderr": bytearray()}
    trunc = {"stdout": False, "stderr": False}
    timed_out = False
    teardown_incomplete = False
    exit_code = 124

    sel = selectors.DefaultSelector()
    try:
        assert proc.stdout is not None and proc.stderr is not None
        os.set_blocking(proc.stdout.fileno(), False)
        os.set_blocking(proc.stderr.fileno(), False)
        sel.register(proc.stdout, selectors.EVENT_READ, "stdout")
        sel.register(proc.stderr, selectors.EVENT_READ, "stderr")

        while True:
            if proc.poll() is not None and not sel.get_map():
                exit_code = proc.wait(timeout=0)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            events = sel.select(timeout=min(remaining, 0.02))
            for key, _mask in events:
                name = key.data
                try:
                    chunk = os.read(key.fd, 4096)
                except BlockingIOError:
                    continue
                except OSError:
                    chunk = b""
                if not chunk:
                    sel.unregister(key.fileobj)
                    try:
                        key.fileobj.close()
                    except OSError:
                        pass
                    continue
                buf = bufs[name]
                cap_rem = max_output_bytes - len(buf)
                if cap_rem > 0:
                    buf.extend(chunk[:cap_rem])
                    if len(chunk) > cap_rem:
                        trunc[name] = True
                else:
                    trunc[name] = True

        if timed_out:
            exit_code = 124
            pgrp_gone = _kill_pgrp_and_verify(proc, pgid)
            _drain_selector_until(sel, bufs, trunc, max_output_bytes, time.monotonic() + 0.05)
            if not pgrp_gone or bool(sel.get_map()):
                teardown_incomplete = True
        else:
            # Verify no stray background descendants remain in the process group.
            if _pgrp_alive(pgid):
                pgrp_gone = _kill_pgrp_and_verify(proc, pgid)
                if not pgrp_gone:
                    teardown_incomplete = True
                elif time.monotonic() > deadline:
                    timed_out = True
                    exit_code = 124
    finally:
        for key in list(sel.get_map().values()):
            try:
                sel.unregister(key.fileobj)
            except (KeyError, ValueError):
                pass
            try:
                key.fileobj.close()
            except OSError:
                pass
        sel.close()
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                try:
                    pipe.close()
                except OSError:
                    pass
        if proc.poll() is None:
            if not _kill_pgrp_and_verify(proc, pgid):
                teardown_incomplete = True

    raw_out = bytes(bufs["stdout"])
    raw_err = bytes(bufs["stderr"])
    truncated = bool(trunc["stdout"] or trunc["stderr"])
    combined = (raw_out + (b"\n" if raw_out and raw_err else b"") + raw_err).decode("utf-8", "replace")
    if len(combined) > MAX_EXCERPT_CHARS:
        combined = combined[:MAX_EXCERPT_CHARS]
        truncated = True
    return exit_code, timed_out, teardown_incomplete, combined, truncated


def _pin_parent_dirfd(path: str) -> tuple[int, str]:
    """Walk every parent directory component with O_DIRECTORY|O_NOFOLLOW (IMG-3).

    Rejects symlinked parent directories, traversal segments ('..'), NUL/backslash,
    and unsafe filenames before returning (pinned_dir_fd, leaf_filename).
    """
    if type(path) is not str or not path:
        raise ValueError("output_json path must be a non-empty string")
    if "\x00" in path or "\\" in path or path.endswith("/"):
        raise ValueError("output_json path is invalid")

    raw_parts = path.split("/")
    if any(p == ".." for p in raw_parts):
        raise ValueError("output_json path must not contain '..' traversal segments")
    if raw_parts[-1] in ("", ".", ".."):
        raise ValueError("output_json path must end with a regular filename")

    if path.startswith("/"):
        parts = [p for p in raw_parts if p and p != "."]
    else:
        rel_parts = [p for p in raw_parts if p and p != "."]
        if not rel_parts:
            raise ValueError("output_json path missing filename")
        cwd_parts = [p for p in os.getcwd().split("/") if p]
        parts = cwd_parts + rel_parts

    if not parts:
        raise ValueError("output_json path missing filename")
    filename = parts[-1]
    if _safe_component(filename.encode("utf-8")) is None:
        raise ValueError(f"output_json filename is unsafe: {filename!r}")
    parent_parts = parts[:-1]

    cur_fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for comp in parent_parts:
            try:
                nxt_fd = os.open(comp, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=cur_fd)
            except OSError as exc:
                raise ValueError(
                    f"output_json parent component {comp!r} rejected (symlink or non-directory): {exc.strerror}"
                ) from None
            os.close(cur_fd)
            cur_fd = nxt_fd
        return cur_fd, filename
    except BaseException:
        os.close(cur_fd)
        raise


def _write_json_atomic(path: str, payload: dict) -> None:
    """Atomically write JSON verdict relative to a symlink-free pinned dirfd (I8, IMG-3)."""
    dir_fd, filename = _pin_parent_dirfd(path)
    tmp_name = f".verifier-{uuid.uuid4().hex}.tmp"
    data = (json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    try:
        try:
            st = os.lstat(filename, dir_fd=dir_fd)
        except FileNotFoundError:
            pass
        else:
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise ValueError("output_json target must not be a symlink, hard link, or special file")

        fd = os.open(
            tmp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=dir_fd,
        )
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                st_now = os.lstat(filename, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
            else:
                if stat.S_ISLNK(st_now.st_mode) or not stat.S_ISREG(st_now.st_mode) or st_now.st_nlink != 1:
                    raise ValueError("output_json target changed to unsafe entry before replace")
            os.replace(tmp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        finally:
            try:
                os.unlink(tmp_name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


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


def _read_observation(path: str) -> str | None:
    """What the probe wrote, unless the agent's code put something else there."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = stream.read(MAX_OBSERVATION_BYTES + 1)
    return data.decode("ascii", "replace") if len(data) <= MAX_OBSERVATION_BYTES else None


def verify_workspace(
    workspace: str,
    *,
    runner: str = DEFAULT_RUNNER,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    pattern: str = DEFAULT_PATTERN,
    test_path: str | None = None,
    baseline_tests: str | None = None,
    baseline_dest: str = "tests",
    probe: str | None = None,
    checks: tuple[str, ...] = (),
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
                "teardown_incomplete": False,
                "duration_ms": _elapsed_ms(),
                "runner": runner,
                "files_copied": copy_res.files,
                "bytes_copied": copy_res.bytes,
                "snapshot_problems": probs,
                "baseline_tests_used": False,
                "summary": f"snapshot rejected ({len(probs)} problem(s): {kinds})",
                "output_excerpt": "",
                "output_truncated": False,
            }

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

        exec_deadline = time.monotonic() + timeout_val
        if probe is not None:
            observations, timed_out, teardown_incomplete = {}, False, False
            for name in checks:
                result = os.path.join(tmp_root, f"{uuid.uuid4().hex}.json")  # no earlier check can write it in advance
                cmd = [sys.executable, "-B", "-I", "-c", _PROBE_RUNNER_CODE, probe, name, result]
                code, late, stuck, _excerpt, _cut = _run_isolated_subprocess(
                    cmd, cwd=work_dir, env=safe_env, deadline=exec_deadline, max_output_bytes=max_output_bytes)
                observations[name] = _read_observation(result) if code == 0 and not late and not stuck else None
                timed_out, teardown_incomplete = timed_out or late, teardown_incomplete or stuck
            return {
                "schema": "sandbox.verifier.v1",
                "source": "independent-verifier",
                "passed": False,
                "exit_code": PROBE_EXIT,
                "timed_out": timed_out,
                "teardown_incomplete": teardown_incomplete,
                "duration_ms": _elapsed_ms(),
                "runner": "probe",
                "files_copied": copy_res.files,
                "bytes_copied": copy_res.bytes,
                "snapshot_problems": [],
                "baseline_tests_used": False,
                "observations": observations,
                "summary": "timed out" if timed_out else "incomplete teardown" if teardown_incomplete else "not judged yet",
                "output_excerpt": "",
                "output_truncated": False,
            }

        baseline_used = False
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
                    "teardown_incomplete": False,
                    "duration_ms": _elapsed_ms(),
                    "runner": runner,
                    "files_copied": copy_res.files,
                    "bytes_copied": copy_res.bytes,
                    "snapshot_problems": probs,
                    "baseline_tests_used": False,
                    "summary": f"baseline tests rejected ({len(probs)} problem(s): {kinds})",
                    "output_excerpt": "",
                    "output_truncated": False,
                }
            if base_res.files == 0:
                return {
                    "schema": "sandbox.verifier.v1",
                    "source": "independent-verifier",
                    "passed": False,
                    "exit_code": 2,
                    "timed_out": False,
                    "teardown_incomplete": False,
                    "duration_ms": _elapsed_ms(),
                    "runner": runner,
                    "files_copied": copy_res.files,
                    "bytes_copied": copy_res.bytes,
                    "snapshot_problems": [{"kind": "empty_baseline_tests", "path": rel_baseline_dest}],
                    "baseline_tests_used": False,
                    "summary": f"baseline tests directory is empty: {rel_baseline_dest}",
                    "output_excerpt": "",
                    "output_truncated": False,
                }
            baseline_used = True

        run_targets: list[tuple[str, str]] = []
        if baseline_tests is not None and rel_baseline_dest is not None:
            # IMG-1: Always discover and execute the trusted baseline independently so
            # unrelated workspace tests can never mask missing or failing baseline checks.
            run_targets.append(("baseline", rel_baseline_dest))
            if rel_test_path is not None and rel_test_path != rel_baseline_dest:
                candidate = os.path.join(work_dir, rel_test_path)
                if not os.path.exists(candidate):
                    return {
                        "schema": "sandbox.verifier.v1",
                        "source": "independent-verifier",
                        "passed": False,
                        "exit_code": 2,
                        "timed_out": False,
                        "teardown_incomplete": False,
                        "duration_ms": _elapsed_ms(),
                        "runner": runner,
                        "files_copied": copy_res.files,
                        "bytes_copied": copy_res.bytes,
                        "snapshot_problems": [{"kind": "missing_test_path", "path": rel_test_path}],
                        "baseline_tests_used": baseline_used,
                        "summary": f"test_path not found in workspace: {rel_test_path}",
                        "output_excerpt": "",
                        "output_truncated": False,
                    }
                run_targets.append(("workspace", rel_test_path))
        else:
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
                        "teardown_incomplete": False,
                        "duration_ms": _elapsed_ms(),
                        "runner": runner,
                        "files_copied": copy_res.files,
                        "bytes_copied": copy_res.bytes,
                        "snapshot_problems": [{"kind": "missing_test_path", "path": rel_test_path}],
                        "baseline_tests_used": baseline_used,
                        "summary": f"test_path not found in workspace: {rel_test_path}",
                        "output_excerpt": "",
                        "output_truncated": False,
                    }
                target = rel_test_path
            run_targets.append(("workspace", target))

        exit_code = 0
        timed_out = False
        teardown_incomplete = False
        excerpts: list[str] = []
        truncated = False
        failed_phase = "workspace"

        for phase, target in run_targets:
            done_r, done_w, tok_r, tok_w, done_tok = -1, -1, -1, -1, ""
            try:
                if runner == "unittest":
                    done_r, done_w = os.pipe()
                    tok_r, tok_w = os.pipe()
                    done_tok = uuid.uuid4().hex
                    os.write(tok_w, done_tok.encode("ascii"))
                    os.close(tok_w); tok_w = -1
                    cmd = [sys.executable, "-B", "-I", "-c", _UNITTEST_RUNNER_CODE, target, pattern_val, str(tok_r), str(done_w)]
                    fds = (tok_r, done_w)
                else:
                    cmd = [sys.executable, "-B", "-I", "-c", _PYTEST_RUNNER_CODE, target, cache_dir, basetemp]
                    fds = ()
                exit_code, timed_out, teardown_incomplete, excerpt, trunc_part = _run_isolated_subprocess(
                    cmd, cwd=work_dir, env=safe_env, deadline=exec_deadline,
                    max_output_bytes=max_output_bytes, pass_fds=fds,
                )
                if tok_r >= 0:
                    os.close(tok_r); tok_r = -1
                if done_w >= 0:
                    os.close(done_w); done_w = -1
                if done_r >= 0:
                    os.set_blocking(done_r, False)
                    try:
                        got = os.read(done_r, 64).decode("ascii", "replace")
                    except BlockingIOError:
                        got = ""
                    if exit_code == 0 and got != done_tok:
                        exit_code = 6
                        excerpt = (excerpt + "\nverifier: runner exited before completing verification").strip()
            finally:
                for fd in (tok_w, tok_r, done_w, done_r):
                    if fd >= 0:
                        os.close(fd)
            if excerpt:
                excerpts.append(excerpt)
            truncated = truncated or trunc_part
            if timed_out or teardown_incomplete or exit_code != 0:
                failed_phase = phase
                break

        combined_excerpt = "\n".join(excerpts)
        if len(combined_excerpt) > MAX_EXCERPT_CHARS:
            combined_excerpt = combined_excerpt[:MAX_EXCERPT_CHARS]
            truncated = True

        duration_ms = _elapsed_ms()
        if teardown_incomplete and not timed_out and exit_code == 0:
            exit_code = 125
        passed = (not timed_out) and (not teardown_incomplete) and (exit_code == 0)

        if timed_out and teardown_incomplete:
            summary = f"timed out after {timeout_val:g}s (incomplete teardown)"
        elif timed_out:
            summary = f"timed out after {timeout_val:g}s"
        elif teardown_incomplete:
            summary = f"incomplete teardown ({runner}, exit_code={exit_code}, {duration_ms}ms)"
        elif passed:
            summary = f"passed ({runner}, exit_code=0, {duration_ms}ms)"
        elif exit_code == 5:
            label = "baseline tests" if failed_phase == "baseline" else "tests"
            summary = f"no {label} discovered ({runner}, exit_code=5)"
        else:
            label = "baseline failed" if failed_phase == "baseline" else "failed"
            summary = f"{label} ({runner}, exit_code={exit_code}, {duration_ms}ms)"

        return {
            "schema": "sandbox.verifier.v1",
            "source": "independent-verifier",
            "passed": passed,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "teardown_incomplete": teardown_incomplete,
            "duration_ms": duration_ms,
            "runner": runner,
            "files_copied": copy_res.files,
            "bytes_copied": copy_res.bytes,
            "snapshot_problems": [],
            "baseline_tests_used": baseline_used,
            "verifier_isolation": _VERIFIER_ISOLATION,
            "summary": summary,
            "output_excerpt": combined_excerpt,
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
    parser.add_argument("--probe", default=None, help="Trusted probe. Reports what its functions return, without a verdict.")
    parser.add_argument("--check", action="append", default=[], help="Name of a function in the probe. Repeat for each one.")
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


def _close_to_children() -> None:
    """The agent's code runs as the same user. Without this it could write to our output through /proc/<pid>/fd."""
    if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE
        raise OSError(ctypes.get_errno(), "PR_SET_DUMPABLE")


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parse_args(argv)
        _close_to_children()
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
            probe=args.probe,
            checks=tuple(args.check),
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
            "teardown_incomplete": False,
            "duration_ms": 0,
            "runner": DEFAULT_RUNNER,
            "files_copied": 0,
            "bytes_copied": 0,
            "snapshot_problems": [],
            "baseline_tests_used": False,
            "summary": f"verifier error: {type(exc).__name__}: {exc}",
            "output_excerpt": "",
            "output_truncated": False,
        }
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    return 0 if verdict.get("passed") else (verdict.get("exit_code") or 1)


if __name__ == "__main__":
    raise SystemExit(main())
