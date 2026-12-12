"""Bounded, durable local event queue for the trusted receiver.

One JSON record per line, fsync after every append. A torn or corrupt tail
left by a crash is truncated during recovery. Queue bounds and write errors
are experiment inputs: the receiver turns them into coverage gaps (D39).
This is a local model, not a WORM store or a SIEM target.

Recovery streams in fixed chunks so its memory stays bounded, and a line is
complete only when terminated by a newline: an unterminated tail is reported,
never committed and never padded with a NUL byte. The committed bytes are
folded into an order-aware SHA-256 digest that is re-checked from disk at
seal, so a same-length rewrite or a reorder of the journal is detected
(review fix 3 / R06). A nonblocking exclusive lock enforces the single
writer across processes (P3); independent external attestation stays open.

A failed append - a short write followed by ENOSPC, or a full write whose
fsync is uncertain - is rolled back to a verifiable safe boundary, so it
never consumes a slot, never leaves durable-looking bytes behind and never
becomes a false acknowledgement (P1, R11).
"""
import fcntl
import hashlib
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
        # Order-aware ingest digest (R06): seeded from the committed material
        # at open() and extended by every durable append, then re-checked
        # from disk at seal.
        self._chain = hashlib.sha256()
        self._disk_digest = hashlib.sha256().digest()

    def open(self):
        if self._fd is not None:
            return self.recover()
        existed = os.path.exists(self.path)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            # P3: one writer per journal. Acquire a nonblocking exclusive lock
            # before any recovery or mutation; a second independent writer is
            # refused rather than assumed away.
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            # Release the descriptor (and any lock) on every failed open.
            os.close(fd)
            raise
        self._fd = fd
        try:
            if not existed:
                # Power-cut durability: the directory entry of a NEW queue
                # file must reach the disk before the first record (R07). A
                # failure here fails closed like any other open error.
                self._sync_directory()
            self._chain = hashlib.sha256()
            return self.recover(seed=self._chain)
        except BaseException:
            # A failed directory sync or recovery must not leak the descriptor
            # or keep holding the writer lock; closing releases both.
            self._fd = None
            os.close(fd)
            raise

    def _sync_directory(self):
        directory = os.path.dirname(self.path) or "."
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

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

    def recover(self, seed=None):
        """Sync counters to disk and truncate any torn or corrupt tail.

        The scan streams in fixed chunks, so recovery memory stays bounded
        (review fix 3). A line counts as complete only when terminated by a
        newline; an unterminated final segment is an uncertain tail that is
        reported through ``torn_bytes``, never committed and never padded
        with a NUL byte. When ``seed`` (a hashlib object) is given, the
        committed bytes are folded into it to (re)establish the order-aware
        ingest digest chain (R06).
        """
        if self._fd is None:
            raise RuntimeError("queue not open")
        os.lseek(self._fd, 0, os.SEEK_SET)
        good = used = 0
        disk = hashlib.sha256()
        pending = b""
        broken = False
        while not broken:
            chunk = os.read(self._fd, 65536)
            if not chunk:
                break
            buf = pending + chunk
            cut = 0
            while True:
                idx = buf.find(b"\n", cut)
                if idx == -1:
                    break
                line = buf[cut:idx]
                try:
                    json.loads(line)
                except ValueError:
                    broken = True
                    break
                good += 1
                segment = buf[cut:idx + 1]
                used += len(segment)
                disk.update(segment)
                if seed is not None:
                    seed.update(segment)
                cut = idx + 1
            if broken:
                break
            pending = buf[cut:]
        size = os.fstat(self._fd).st_size
        torn = size - used if size > used else 0
        if used != size:
            os.ftruncate(self._fd, used)
            os.fsync(self._fd)
        os.lseek(self._fd, used, os.SEEK_SET)
        self._count = good
        self._bytes = used
        self._disk_digest = disk.digest()
        return QueueStats(committed=good, bytes_used=used, torn_bytes=torn)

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
        # P1 / R11: the physical write, the slot reservation and the confirmed
        # durability are tracked separately. A short write followed by ENOSPC,
        # or a full write whose fsync is uncertain, is rolled back to a
        # verifiable safe boundary so it neither consumes a slot nor leaves
        # durable-looking bytes. Acknowledged rows are never touched and a
        # failed write never becomes a false acknowledgement.
        start = self._bytes
        reserved = self._count
        saved_chain = self._chain.copy()
        view = memoryview(line)
        try:
            while view:
                try:
                    written = os.write(self._fd, view)
                except OSError as exc:
                    raise SaveFailure(f"durable append failed: {exc}") from exc
                if written <= 0:
                    # A zero-length write makes no progress; fail closed
                    # instead of spinning forever (review fix 3 / R07).
                    raise SaveFailure("durable append made no progress")
                view = view[written:]
            # The bytes are on disk from here, so fold them into the order-
            # aware ingest digest before the sync (R06).
            self._chain.update(line)
            try:
                os.fsync(self._fd)
            except OSError as exc:
                raise SaveFailure(f"fsync failed: {exc}") from exc
        except (SaveFailure, OSError):
            self._rollback(start, reserved, saved_chain)
            raise
        self._count = reserved + 1
        self._bytes = start + len(line)
        return self._count

    def _rollback(self, start, reserved, chain):
        """Restore a verifiable safe append boundary after a failed write.

        Drops the partial or uncertain bytes, frees the reservation and
        restores the digest chain, so a later append reuses the slot and
        previously acknowledged rows survive (P1, R11). The sync is
        best-effort: a failing device must not mask the original error.
        """
        self._count = reserved
        self._bytes = start
        self._chain = chain
        try:
            os.ftruncate(self._fd, start)
            os.lseek(self._fd, start, os.SEEK_SET)
            os.fsync(self._fd)
        except OSError:
            pass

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

    def intact(self):
        """True when the on-disk ordered material still matches the ingest
        digest chain (R06). Reflects the most recent recover(); call it right
        after recovery. An in-process single-writer guard, not external
        attestation."""
        return self._disk_digest == self._chain.digest()

    @property
    def committed(self):
        return self._count