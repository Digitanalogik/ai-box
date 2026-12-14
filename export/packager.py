"""Deterministic SHA-256 tar packager with O_NOFOLLOW + dirfd-pinned reads (M1.3 / F09).

Reaches every directory through an open dir_fd and reads every file through a
dirfd-relative O_NOFOLLOW open; it never calls open() on an untrusted path. Anything
it cannot read or name unambiguously is a recorded problem and the export fails
closed: no tar is written while any problem remains.
"""
import errno
import fnmatch
import hashlib
import io
import os
import stat
import tarfile
from dataclasses import dataclass

# Build caches and git internals never leave the sandbox (same set as the diff gate).
IGNORE_DIRS = frozenset({".venv", "node_modules", "__pycache__", ".pytest_cache", ".git"})
EXPORT_IGNORE = (".venv/*", "node_modules/*", "*__pycache__*", ".pytest_cache/*")

PROBLEM_KINDS = ("symlink", "hard_link", "special_file", "ambiguous_path", "unreadable",
                 "file_too_large", "too_many_files", "export_too_large")

CHUNK = 1 << 20


@dataclass(frozen=True)
class ExportLimits:
    """Per-run ceilings; exceeding any bound fails the export closed."""
    max_file_bytes: int = 50_000_000
    max_files: int = 10_000
    max_total_bytes: int = 250_000_000

    def __post_init__(self):
        for value in (self.max_file_bytes, self.max_files, self.max_total_bytes):
            if type(value) is not int or value < 1:
                raise ValueError("invalid export limit")


@dataclass(frozen=True)
class Problem:
    kind: str
    path: str


@dataclass(frozen=True)
class PackResult:
    sha256: str | None      # None while any problem remains (fail closed)
    files: int
    bytes: int
    problems: tuple[Problem, ...]

    @property
    def ok(self):
        return not self.problems


def _display(raw):
    """A printable, path-safe rendering of a name that may not be valid UTF-8."""
    return raw.decode("utf-8", "backslashreplace")


def _safe_component(raw):
    """A name a reviewer and every tool read the same way: strict UTF-8, no control
    characters, no backslashes, no '.'/'..', no leading or trailing blanks."""
    try:
        name = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in name) or "\\" in name:
        return None
    return name if name == name.strip() and name not in (".", "..") else None


def _collect(root_fd, limits):
    """Iterative dirfd walk. Returns (files, total_bytes, problems); files are
    (rel, name, lstat) tuples and every problem is a structured rejection."""
    files, problems, total = [], [], 0
    stack = [(root_fd, "")]
    opened = set()
    try:
        while stack:
            dir_fd, prefix = stack.pop()
            try:
                with os.scandir(dir_fd) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError:
                problems.append(Problem("unreadable", prefix or "."))
                continue
            for entry in entries:
                raw = os.fsencode(entry.name)
                name = _safe_component(raw)
                if name is None:
                    problems.append(Problem("ambiguous_path", _display(raw)))
                    continue
                rel = prefix + name
                if any(fnmatch.fnmatchcase(rel, g) for g in EXPORT_IGNORE):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    problems.append(Problem("unreadable", rel))
                    continue
                if stat.S_ISLNK(st.st_mode):
                    problems.append(Problem("symlink", rel))
                elif stat.S_ISDIR(st.st_mode):
                    if name in IGNORE_DIRS:
                        continue
                    try:
                        sub = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                                      dir_fd=dir_fd)
                    except OSError:
                        problems.append(Problem("unreadable", rel))
                        continue
                    opened.add(sub)
                    stack.append((sub, rel + "/"))
                elif stat.S_ISREG(st.st_mode):
                    if st.st_nlink > 1:
                        problems.append(Problem("hard_link", rel))
                    elif st.st_size > limits.max_file_bytes:
                        problems.append(Problem("file_too_large", rel))
                    else:
                        files.append((rel, name, st))
                        total += st.st_size
                else:
                    # FIFOs, sockets and devices: rejected by mode alone, never opened.
                    problems.append(Problem("special_file", rel))
    finally:
        for fd in opened:
            os.close(fd)
    if len(files) > limits.max_files:
        problems.append(Problem("too_many_files", str(len(files))))
    if total > limits.max_total_bytes:
        problems.append(Problem("export_too_large", str(total)))
    return files, total, problems


def _read_pinned(root_fd, rel, expect_size):
    """Read rel fully through dirfd-relative O_NOFOLLOW opens; never follows links."""
    parts = rel.split("/")
    opened = []
    try:
        dir_fd = root_fd
        for part in parts[:-1]:
            dir_fd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=dir_fd)
            opened.append(dir_fd)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                    or st.st_size != expect_size):
                raise OSError(errno.ESTALE, "file changed under the gate", rel)
            chunks, got = [], 0
            while got < st.st_size:
                chunk = os.read(fd, min(CHUNK, st.st_size - got))
                if not chunk:
                    raise OSError(errno.ESTALE, "short read under the gate", rel)
                chunks.append(chunk)
                got += len(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)
    finally:
        for fd in opened:
            os.close(fd)


class _KeepOpen(io.BytesIO):
    """BytesIO that ignores close() so tarfile can flush into it."""
    def close(self):
        pass


def _tar_bytes(entries):
    """Deterministic GNU tar bytes: sorted entries, mtime 0, uid/gid 0, 0644/0755."""
    buf = _KeepOpen()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for rel, data, st in entries:
            ti = tarfile.TarInfo(rel)
            ti.size, ti.mtime, ti.uid, ti.gid = len(data), 0, 0, 0
            ti.uname = ti.gname = ""
            ti.mode = 0o755 if st.st_mode & 0o111 else 0o644
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def _write_tar_bytes(data, out_path):
    """Atomically land the tar (tmp + fsync + replace + dir fsync). Parent must exist."""
    tmp = f"{out_path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, out_path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
    dfd = os.open(os.path.dirname(os.path.abspath(out_path)), os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def sha256_file(path):
    """Streaming SHA-256 of a trusted platform-written file (used at approval time)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def pack(root, out_path=None, *, limits=ExportLimits()):
    """Pack a frozen workspace into a deterministic tar.

    root must be a real directory (the orchestrator's frozen /workspace). When any
    problem is recorded, sha256 is None and no artifact is written (fail closed).
    When out_path is given and the tree is clean, the tar is written atomically.
    """
    root_fd = os.open(root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        files, total, problems = _collect(root_fd, limits)
        problems = sorted(problems, key=lambda p: (p.path, p.kind))
        if problems:
            return PackResult(None, len(files), total, tuple(problems))
        entries = []
        for rel, _name, st in sorted(files, key=lambda f: f[0]):
            try:
                entries.append((rel, _read_pinned(root_fd, rel, st.st_size), st))
            except OSError:
                problems.append(Problem("unreadable", rel))
        if problems:
            problems.sort(key=lambda p: (p.path, p.kind))
            return PackResult(None, len(files), total, tuple(problems))
        data = _tar_bytes(entries)
        sha = hashlib.sha256(data).hexdigest()
        if out_path is not None:
            _write_tar_bytes(data, out_path)
        return PackResult(sha, len(files), total, ())
    finally:
        os.close(root_fd)