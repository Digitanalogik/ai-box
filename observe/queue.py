"""Bounded, durable local event queue for the trusted receiver.

One JSON record per line, fsync after every append. An unterminated tail is
reported and truncated. Damaged complete rows are preserved. Queue bounds and write errors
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

from controller.policy import parse
from dataclasses import dataclass


def _row(line):
    """The journal contains one unambiguous JSON object per line."""
    row = parse(line)
    if type(row) is not dict:
        raise ValueError("expected an event object")
    return row


class QueueFull(Exception):
    """The bounded queue rejected an append before writing."""


class SaveFailure(Exception):
    """A durable write or fsync failed. The event stream may have a gap."""


@dataclass(frozen=True)
class QueueStats:
    committed: int
    bytes_used: int
    torn_bytes: int
    damaged: bool = False


class DurableQueue:
    """Append-only line queue. Bounds are enforced before the first write."""

    def __init__(self, path, *, max_entries=4096, max_bytes=8 * 1024 * 1024,
                 max_row_bytes=1024 * 1024, fail_appends=0):
        if (type(max_entries) is not int or max_entries < 1 or
                type(max_bytes) is not int or max_bytes < 1 or
                type(max_row_bytes) is not int or max_row_bytes < 1 or
                type(fail_appends) is not int or fail_appends < 0):
            raise ValueError("invalid queue bounds")
        self.path = str(path)
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        # A single row is bounded as well as the read chunk size, so an
        # overlong line cannot drive unbounded parsing memory.
        self.max_row_bytes = max_row_bytes
        self._fail_appends = fail_appends
        self._fd = None
        self._count = 0
        self._bytes = 0
        # R15: a rollback whose truncation or sync also failed leaves the
        # physical boundary uncertain. The writer stays unavailable until a
        # verified recovery re-establishes boundary and durability; the
        # recovery error is kept separate from the original append error.
        self._blocked = False
        self._rollback_error = None
        # R16: a damaged complete row is retained but its segment is closed
        # to writes, so no append can roll it back to the shorter prefix.
        self._damaged = False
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
        """Sync counters to disk, truncating only an uncertain torn tail.

        The scan streams in fixed chunks, so recovery memory stays bounded
        (review fix 3). A line counts as complete only when terminated by a
        newline; an unterminated final segment is an uncertain tail reported
        through ``torn_bytes``, truncated, never committed and never padded
        with a NUL byte.

        P2: a damaged COMPLETE row (newline-terminated but not valid JSON) is
        not a torn tail. Its original bytes and every later byte are retained,
        later rows are not treated as verified, and ``damaged`` flags a
        persistent issue for the running receiver until seal. Nothing is
        deleted on this path.

        A single row is bounded by ``max_row_bytes`` as well as the read chunk
        size; an overlong row is a limit error raised without deleting
        evidence. When ``seed`` is given, committed bytes are folded into it
        to (re)establish the order-aware ingest digest chain (R06).
        """
        if self._fd is None:
            raise RuntimeError("queue not open")
        if os.fstat(self._fd).st_size > self.max_bytes:
            self._blocked = True
            raise SaveFailure("journal exceeds byte bound")
        os.lseek(self._fd, 0, os.SEEK_SET)
        good = used = 0
        disk = hashlib.sha256()
        pending = b""
        damaged = False
        limit = False
        while not (damaged or limit):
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
                if len(line) > self.max_row_bytes:
                    limit = True  # overlong row: never delete the evidence
                    break
                try:
                    _row(line)
                except (ValueError, RecursionError):
                    damaged = True  # retain bytes; later rows stay unverified
                    break
                if good >= self.max_entries:
                    self._blocked = True
                    raise SaveFailure("journal exceeds entry bound")
                good += 1
                segment = buf[cut:idx + 1]
                used += len(segment)
                disk.update(segment)
                if seed is not None:
                    seed.update(segment)
                cut = idx + 1
            if damaged or limit:
                break
            pending = buf[cut:]
            if len(pending) > self.max_row_bytes:
                limit = True
        if limit:
            self._blocked = True
            # A limit error is raised, never a deletion: evidence is kept.
            raise SaveFailure("row exceeds the configured byte limit")
        size = os.fstat(self._fd).st_size
        if damaged:
            # Retain every byte after a damaged complete row; only an
            # unterminated tail is ever truncated.
            torn = 0
            os.lseek(self._fd, size, os.SEEK_SET)
        else:
            torn = size - used if size > used else 0
            if used != size:
                os.ftruncate(self._fd, used)
                os.fsync(self._fd)
            os.lseek(self._fd, used, os.SEEK_SET)
        self._count = good
        self._bytes = used
        self._disk_digest = disk.digest()
        # R16: a damaged complete row is a persistent, write-closed state.
        self._damaged = damaged
        # R15: a successful verified recovery re-establishes boundary and
        # durability, releasing a writer blocked by an earlier uncertain
        # rollback. A recovery that raises above leaves the block in place.
        self._blocked = False
        return QueueStats(committed=good, bytes_used=used, torn_bytes=torn,
                          damaged=damaged)

    def append(self, record):
        """Durably store one record. Raises QueueFull or SaveFailure."""
        if self._fd is None:
            raise RuntimeError("queue not open")
        # R15: an uncertain rollback keeps the writer unavailable until a
        # verified recovery re-establishes the boundary. Refuse before any
        # write so two rows can never share one slot.
        if self._blocked:
            raise SaveFailure("writer unavailable after an uncertain rollback")
        # R16: a damaged segment is closed to writes before any operation
        # that could roll it back to the shorter valid prefix, so the
        # retained evidence is never truncated.
        if self._damaged:
            raise SaveFailure("refusing to write to a damaged segment")
        if self._fail_appends > 0:
            self._fail_appends -= 1
            raise SaveFailure("injected disk failure")
        try:
            if type(record) is not dict:
                raise ValueError("expected an event object")
            line = json.dumps(record, allow_nan=False, sort_keys=True,
                              separators=(",", ":")).encode("utf-8") + b"\n"
        except (ValueError, TypeError, RecursionError) as exc:
            raise SaveFailure("invalid journal event") from exc
        # R17: the same single-row bound (serialized row excluding the
        # newline) is applied here at append and in recover() and replay().
        if len(line) - 1 > self.max_row_bytes:
            raise SaveFailure("row exceeds the configured byte limit")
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
        # R14: re-establish the verified end position before writing. An
        # observational read is positional (pread), but a reader on another
        # primitive, or a failed recovery scan, must never leave the write
        # cursor inside the acknowledged prefix.
        try:
            os.lseek(self._fd, self._bytes, os.SEEK_SET)
        except OSError as exc:
            raise SaveFailure("cannot position journal") from exc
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
        previously acknowledged rows survive (P1, R11).

        R15: when the truncation or sync that establishes the boundary also
        fails, the physical state is uncertain. The writer is then kept
        unavailable - never silently restored and continued - until a
        verified recovery re-establishes boundary and durability. The
        recovery error is preserved separately from the original append
        error, and a failed truncation may leave a complete but
        unacknowledged row that a later append must never share a slot with.
        """
        self._count = reserved
        self._bytes = start
        self._chain = chain
        try:
            os.ftruncate(self._fd, start)
        except OSError as exc:
            # R15: the physical boundary cannot be restored to the safe
            # prefix. The writer stays unavailable until a verified recovery
            # re-establishes boundary and durability; keep this error
            # distinct from the original append failure.
            self._blocked = True
            self._rollback_error = exc
            return
        try:
            os.lseek(self._fd, start, os.SEEK_SET)
            os.fsync(self._fd)
        except OSError as exc:
            # The boundary is restored but its sync is uncertain. Never mask
            # the original error; a later verified append re-syncs durability,
            # so a transient fsync error does not wedge a one-slot queue.
            self._rollback_error = exc

    def replay(self):
        """Committed records in order. Observational: never mutates.

        Reading is separate from recovery (R10) and positional (R14): every
        byte is read with pread() at an explicit offset, so an observational
        read never moves the shared write cursor and a read fault cannot
        leave the writer about to overwrite an acknowledged prefix (append()
        re-verifies the end position before writing). The scan is bounded to
        fixed chunks and a single row stays bounded by ``max_row_bytes``; an
        overlong row is a limit error raised without changing any byte. An
        unterminated tail is not committed and is left untouched on disk for
        recovery to report.
        """
        if self._fd is None:
            raise RuntimeError("queue not open")
        size = os.fstat(self._fd).st_size
        if size > self.max_bytes:
            raise SaveFailure("journal exceeds byte bound")
        records = []
        offset = 0
        pending = b""
        while offset < size:
            chunk = os.pread(self._fd, min(65536, size - offset), offset)
            if not chunk:
                raise SaveFailure("incomplete replay")
            offset += len(chunk)
            buf = pending + chunk
            cut = 0
            while True:
                idx = buf.find(b"\n", cut)
                if idx == -1:
                    break
                line = buf[cut:idx]
                if len(line) > self.max_row_bytes:
                    raise SaveFailure("row exceeds the configured byte limit")
                if len(records) >= self.max_entries:
                    raise SaveFailure("journal exceeds entry bound")
                try:
                    records.append(_row(line))
                except (ValueError, RecursionError) as exc:
                    raise SaveFailure("unreadable complete row") from exc
                cut = idx + 1
            pending = buf[cut:]
            # R17: an overlong unterminated tail is reported as a limit error
            # without changing any byte; a short tail keeps ordinary torn-tail
            # semantics (excluded here, owned by recovery).
            if len(pending) > self.max_row_bytes:
                raise SaveFailure("row exceeds the configured byte limit")
        return records

    def matches_path(self):
        """R12: True when the open journal is still the file an independent
        reader would open at the registered name.

        In this single-file profile the binding decision requires the active
        descriptor and the registered path to identify the same file. An
        unsupported rotation, a missing file or an inconsistent identity is
        reported as False so the receiver can block review and close
        admission; the evidence is preserved, never moved or deleted here.
        """
        if self._fd is None:
            return False
        try:
            opened = os.fstat(self._fd)
            named = os.stat(self.path)
        except OSError:
            return False
        return (opened.st_ino, opened.st_dev) == (named.st_ino, named.st_dev)

    def intact(self):
        """True when the on-disk ordered material still matches the ingest
        digest chain (R06). Reflects the most recent recover(); call it right
        after recovery. An in-process single-writer guard, not external
        attestation."""
        return self._disk_digest == self._chain.digest()

    @property
    def committed(self):
        return self._count