"""Bounded, durable local event queue for the trusted receiver.

One JSON record per line, fsync after every append. A torn or corrupt tail
left by a crash is truncated during recovery. Queue bounds and write errors
are experiment inputs: the receiver turns them into coverage gaps (D39).
This is a local model, not a WORM store or a SIEM target.
"""
import json
import os
from dataclasses import dataclass


class QueueFull(Exception):
    """The bounded queue rejected an append before writing."""


class SaveFailure(Exception):
    """A durable write or fsync failed. The event stream may have a gap."""


@dataclass(frozen=True)
class QueueStats:
    committed: int
    bytes_used: int
    torn_bytes: int


class DurableQueue:
    """Append-only line queue. Bounds are enforced before the first write."""

    def __init__(self, path, *, max_entries=4096, max_bytes=8 * 1024 * 1024,
                 fail_appends=0):
        if (type(max_entries) is not int or max_entries < 1 or
                type(max_bytes) is not int or max_bytes < 1 or
                type(fail_appends) is not int or fail_appends < 0):
            raise ValueError("invalid queue bounds")
        self.path = str(path)
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._fail_appends = fail_appends
        self._fd = None
        self._count = 0
        self._bytes = 0

    def open(self):
        if self._fd is None:
            self._fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        return self.recover()

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def recover(self):
        """Sync counters to disk and truncate any torn or corrupt tail."""
        if self._fd is None:
            raise RuntimeError("queue not open")
        os.lseek(self._fd, 0, os.SEEK_SET)
        raw = b""
        while True:
            chunk = os.read(self._fd, 65536)
            if not chunk:
                break
            raw += chunk
        lines = raw.split(b"\n")
        if raw.endswith(b"\n"):
            lines.pop()  # final split artifact, not a record
        good = used = 0
        for line in lines:
            try:
                json.loads(line)
            except ValueError:
                break
            good += 1
            used += len(line) + 1
        if used != len(raw):
            os.ftruncate(self._fd, used)
            os.fsync(self._fd)
        self._count = good
        self._bytes = used
        return QueueStats(committed=good, bytes_used=used, torn_bytes=len(raw) - used)

    def append(self, record):
        """Durably store one record. Raises QueueFull or SaveFailure."""
        if self._fd is None:
            raise RuntimeError("queue not open")
        if self._fail_appends > 0:
            self._fail_appends -= 1
            raise SaveFailure("injected disk failure")
        line = json.dumps(record, sort_keys=True,
                          separators=(",", ":")).encode("utf-8") + b"\n"
        if (self._count + 1 > self.max_entries or
                self._bytes + len(line) > self.max_bytes):
            raise QueueFull("queue bounds reached")
        view = memoryview(line)
        while view:
            try:
                written = os.write(self._fd, view)
            except OSError as exc:
                raise SaveFailure(f"durable append failed: {exc}") from exc
            view = view[written:]
        try:
            os.fsync(self._fd)
        except OSError as exc:
            raise SaveFailure(f"fsync failed: {exc}") from exc
        self._count += 1
        self._bytes += len(line)
        return self._count

    def replay(self):
        """Committed records in order. Recovers the tail first."""
        self.recover()
        os.lseek(self._fd, 0, os.SEEK_SET)
        raw = b""
        while True:
            chunk = os.read(self._fd, 65536)
            if not chunk:
                break
            raw += chunk
        return [json.loads(line) for line in raw.split(b"\n") if line]

    @property
    def committed(self):
        return self._count