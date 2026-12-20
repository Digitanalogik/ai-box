"""Trusted receiver for the local lab: peer binding, durable queue, watchdog
and host gate. Implements the locally testable parts of backlog task 1.6
(D14, D39, D54, D55). Cluster delivery, the OTel relay and true peer
processes remain open work.

Every record is bound to the pre-registered channel register before any
normalization. Records that fail peer verification, exceed the queue bounds
or fail a durable write are noted in the health log, lock the session and
drain the host. Program stdout is never an input.
"""
import fcntl
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns

from jsonschema.exceptions import ValidationError

from controller.policy import RULES, digest, parse
from observe.decision import HOLD, Result, STOP, Session
from observe.events import validate
from observe.queue import DurableQueue, QueueFull, SaveFailure

HEARTBEAT_BUDGET_NS = 5 * 10**9


@dataclass(frozen=True)
class HealthEntry:
    at_ns: int
    channel: str
    reason: str
    record_sha256: str | None


class Watchdog:
    """Liveness watcher. A channel silent beyond its budget locks the host.

    run() is the external-watcher loop. With an injected clock and a stop
    predicate it is deterministic, so tests need no threads or real sleeps.
    A production watcher runs as a separate process (backlog 1.6, 5.7).
    """

    def __init__(self, budget_ns=HEARTBEAT_BUDGET_NS, clock=monotonic_ns):
        if type(budget_ns) is not int or budget_ns < 1:
            raise ValueError("invalid budget")
        self.budget_ns = budget_ns
        self.clock = clock
        self.beats = {}

    def register(self, channels, now_ns):
        for channel in channels:
            self.beats.setdefault(channel, now_ns)

    def beat(self, channel, now_ns):
        self.beats[channel] = now_ns

    def overdue(self, now_ns):
        return tuple(sorted(c for c, t in self.beats.items()
                            if now_ns - t > self.budget_ns))

    def run(self, on_breach, should_stop):
        """Poll until should_stop() is true. Calls on_breach once per channel."""
        seen = []
        while not should_stop():
            now = self.clock()
            for channel in self.overdue(now):
                if channel not in seen:
                    seen.append(channel)
                    on_breach(channel, now)
        return tuple(seen)


class HostGate:
    """Host admission control (D14). New work is refused while a gap is
    unresolved. Runs open at drain time become suspects whose results lock;
    reopening needs an operator evidence digest after every suspect is
    accounted for. Export approval stays a separate one-time right.

    A drain also marks every run it caught open as affected (R09). That
    uncertain-interval lock is remembered per run and survives account() and
    resolve(), so reopening admission for new work never clears a past gap
    (D14: a healthy new beat does not repair an old gap).

    Q2 / P5: open_state() binds a gate to one explicit local state directory.
    Admission, open attempts, the active drain, suspects, affected runs and
    outstanding resolution are persisted before the call returns, so they
    survive process exit. Unfinished runs on restart become suspects and block
    admission; a host whose suspects are all accounted for stays drained until
    explicit resolution. A single-owner lock stops a second owner issuing
    contradictory admissions. HostGate() itself stays in memory, unchanged."""

    # Local PoC generation. Exhaustion refuses work instead of evicting IDs.
    LIMIT = 4096
    MAX_STATE = 4 * 1024 * 1024
    ID = re.compile(r"[A-Za-z0-9._-]{1,128}")

    def __init__(self):
        self._open = set()
        self._finished = set()
        self._suspects = set()
        self._affected = set()
        self._drained = False
        self.resolutions = []
        self._state_path = None
        self._lock_fd = None
        self._owner_marker = None
        self._closed = False
        # A failed publication is ambiguous even if replace() already returned.
        # Only a new owner can reconcile a poisoned generation.
        self._persist_failed = False

    def _mutable(self):
        if self._closed:
            raise RuntimeError("host gate is closed")

    @staticmethod
    def _sync_folder(folder):
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _persist(self):
        """Atomically write admission state before a mutating call returns.

        A crash mid-write leaves the last committed state or a temporary file
        that load ignores, so an interrupted write is never mistaken for valid
        state (P5 crash assumption: atomic rename plus a directory fsync).
        """
        self._mutable()
        if self._state_path is None:
            return
        state = {"version": 2, "open": sorted(self._open),
                 "finished": sorted(self._finished),
                 "suspects": sorted(self._suspects),
                 "affected": sorted(self._affected), "drained": self._drained,
                 "resolutions": list(self.resolutions)}
        data = memoryview(json.dumps(state, sort_keys=True).encode("utf-8"))
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            try:
                while data:  # a short write never becomes the committed state
                    written = os.write(fd, data)
                    if written <= 0:
                        raise OSError("state write made no progress")
                    data = data[written:]
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp, self._state_path)
            self._sync_folder(self._state_path.parent)
        except OSError:
            self._persist_failed = True
            self._drained = True
            raise

    @classmethod
    def open_state(cls, folder, *, create=False):
        """Provision (create=True) or reopen (create=False) a persistent host.

        create=True provisions a previously absent directory and refuses an
        existing one without modifying it. create=False reopens existing state
        and reconciles unfinished attempts before returning a usable gate; if
        the state is missing, damaged or unverifiable it refuses rather than
        silently provisioning. The single-owner lock is released by close().
        """
        folder = Path(folder)
        if create:
            if folder.exists():
                raise FileExistsError(f"refusing to replace host state: {folder}")
            folder.mkdir(mode=0o700, parents=True)
            cls._sync_folder(folder.parent)
        elif not folder.is_dir():
            raise FileNotFoundError(f"no persistent host state at {folder}")
        gate = cls()
        gate._state_path = folder / "host-state.json"
        lock_fd = os.open(folder / "host.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        gate._lock_fd = lock_fd
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(lock_fd)
            gate._lock_fd = None
            raise
        try:
            marker = folder / "owner.active"
            if create:
                gate._persist()
            else:
                gate._load_state()
            # This flag survives failed directory sync after replace and an
            # unclean process exit. Never remove a prior owner's marker until
            # its effect has been persisted by a new, exclusive owner.
            if marker.exists():
                gate.drain()
            else:
                fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            cls._sync_folder(folder)
            gate._owner_marker = marker
        except BaseException:
            gate.close()
            raise
        return gate

    def _load_state(self):
        """Refuse ambiguous snapshots before making admission available."""
        try:
            with self._state_path.open("rb") as stream:
                raw = stream.read(self.MAX_STATE + 1)
            if len(raw) > self.MAX_STATE:
                raise ValueError("state too large")
            state = parse(raw)
            fields = {"version", "open", "finished", "affected", "suspects",
                      "drained", "resolutions"}
            if (not isinstance(state, dict) or set(state) != fields
                    or type(state["version"]) is not int or state["version"] != 2
                    or type(state["drained"]) is not bool):
                raise ValueError("unsupported schema")
            def ids(key):
                values = state[key]
                if (type(values) is not list or len(values) > self.LIMIT
                        or any(type(v) is not str or not self.ID.fullmatch(v) for v in values)
                        or len(set(values)) != len(values)):
                    raise ValueError("invalid identifiers")
                return set(values)
            self._open, self._finished = ids("open"), ids("finished")
            self._affected, self._suspects = ids("affected"), ids("suspects")
            self._drained = state["drained"]
            self.resolutions = state["resolutions"]
            if (self._open & self._finished
                    or len(self._open | self._finished) > self.LIMIT
                    or not self._affected <= (self._open | self._finished)
                    or not self._suspects <= self._affected
                    or self._suspects != (self._open if self._drained else set())
                    or type(self.resolutions) is not list or len(self.resolutions) > self.LIMIT
                    or any(type(r) is not str or not re.fullmatch(r"[a-f0-9]{64}", r)
                           for r in self.resolutions)):
                raise ValueError("contradictory host state")
        except (OSError, ValueError, RecursionError) as exc:
            raise RuntimeError("missing, unsupported or inconsistent host state") from exc
        if self._open:
            self._suspects.update(self._open)
            self._affected.update(self._open)
            self._drained = True

    def close(self):
        """A failed mutation leaves a durable warning for the next owner."""
        if self._closed:
            return
        self._closed = True
        try:
            if self._owner_marker is not None and not self._persist_failed:
                self._owner_marker.unlink()
                self._sync_folder(self._owner_marker.parent)
        finally:
            if self._lock_fd is not None:
                os.close(self._lock_fd)
                self._lock_fd = None

    def request(self, run_id):
        if (self._closed or self._drained or self._persist_failed
                or type(run_id) is not str or not self.ID.fullmatch(run_id)
                or run_id in self._open or run_id in self._finished
                or len(self._open) + len(self._finished) >= self.LIMIT):
            return False
        self._open.add(run_id)
        try:
            self._persist()
        except OSError:
            self._open.discard(run_id)
            raise
        return True

    def account(self, run_id):
        self._mutable()
        if self._persist_failed or run_id not in self._open:
            return False
        self._open.remove(run_id)
        self._suspects.discard(run_id)
        self._finished.add(run_id)
        try:
            self._persist()
        except OSError:
            self._finished.remove(run_id)
            self._open.add(run_id)
            self._suspects.update(self._open)
            self._affected.update(self._open)
            raise
        return True

    def drain(self):
        self._mutable()
        self._drained = True
        self._suspects.update(self._open)
        self._affected.update(self._open)
        self._persist()

    def mark_unfinished(self, run_id):
        """Record a run left open by a previous session (P5 receiver restart).

        A restarted receiver reopening an unsealed journal cannot vouch for the
        earlier run: it becomes a suspect, is marked affected and admission
        closes until it is accounted for and the host explicitly resolved.
        """
        self._mutable()
        if (type(run_id) is not str or not self.ID.fullmatch(run_id)
                or (run_id not in self._open and run_id not in self._finished
                    and len(self._open) + len(self._finished) >= self.LIMIT)):
            self.drain()
            raise ValueError("cannot attribute another unfinished run")
        self._finished.discard(run_id)
        self._open.add(run_id)
        self.drain()

    def suspects(self):
        return tuple(sorted(self._suspects))

    def was_affected(self, run_id):
        """R09: True when this run was admitted during a past host drain.

        The lock is per run and persistent across account()/resolve(); a
        resolved old incident keeps the run held without re-closing a host
        that is healthy again."""
        return run_id in self._affected

    @property
    def drained(self):
        return self._drained

    def resolve(self, evidence):
        if (type(evidence) is not str or len(evidence) != 64 or
                any(c not in "0123456789abcdef" for c in evidence)):
            raise ValueError("missing evidence digest")
        self._mutable()
        if (not self._drained or self._open or self._suspects or self._persist_failed
                or len(self.resolutions) >= self.LIMIT):
            return False
        self._drained = False
        self.resolutions.append(evidence)
        try:
            self._persist()  # P5: resolution and affected history stay durable
        except OSError:
            self._drained = True  # an unrecorded resolution never reopens the host
            self.resolutions.pop()
            raise
        return True


class TrustedReceiver:
    """Binds raw channels before normalization and stores what passes (D55).

    channels maps each pre-registered source to its unique session epoch,
    bound before the run. The durable queue, watchdog and gate report into
    the health log; any failure calls Session.gap() and HostGate.drain().
    """

    def __init__(self, binding, channels, queue_path, *, gate=None,
                 budget_ns=HEARTBEAT_BUDGET_NS, clock=monotonic_ns, **queue_options):
        self.session = Session(binding, channels)
        self.channels = dict(channels)
        self.clock = clock
        # The shared gate is live before the first queue operation, so an
        # open error locks the host instead of escaping with admission still
        # open (review fix 3 / R07).
        self.gate = gate if gate is not None else HostGate()
        self.health = []
        self.health_omitted = 0
        self.accepted = 0
        # Explicit separation (fix 2, D54): sequence continuity lives in
        # Session (by_seq/last), event identity in _identified (event_id ->
        # body digest, recorded once at evaluation), durable acknowledgement
        # in _stored (event ids whose write succeeded), and save success in
        # the queue (committed count). R13: an exact redelivery is either
        # free (already stored) or a storage retry only (identified but not
        # stored); neither moves the watchdog, repeats policy evaluation,
        # restamps a timestamp or adds a new unique event, so the original
        # keeps its received_at, position and acknowledgement.
        self._identified = {}
        self._stored = set()
        self.queue = DurableQueue(queue_path, **queue_options)
        self.limit = self.queue.max_entries + 32
        self.session.event_limit = self.limit
        try:
            stats = self.queue.open()
        except (OSError, SaveFailure, QueueFull):
            # R17: an open that fails on bounds, a row limit or I/O is
            # converted to a sticky gap and a closed gate before it
            # propagates, so a failed initial directory sync or recovery
            # never leaves admission open. The writer lock is released by
            # DurableQueue.open() on every failed open.
            self._note("receiver", "queue_open")
            raise
        self.watchdog = Watchdog(budget_ns, clock)
        self.watchdog.register(self.channels, clock())
        if stats.damaged:
            # R16: a damaged complete row closes the shared gate at open and
            # preserves every original byte; the segment is write-closed so a
            # later failed append can never truncate the retained evidence.
            self._note("receiver", "damaged")
        elif stats.torn_bytes:
            self._note("receiver", "lost")
        elif self.session.drained:
            self._note("receiver", "ambiguous")
        if stats.committed:
            try:
                self._close_on_reopen()
            except BaseException:
                self.queue.close()
                raise

    def _close_on_reopen(self):
        """Never reuse an unsealed segment, including a previous source epoch."""
        self.session.gap()
        self._drain_gate()
        try:
            ids = set()
            for item in self.queue.replay():
                validate(item)
                ids.add(item["run_id"])
                if len(ids) > self.gate.LIMIT:
                    raise ValueError("too many prior run IDs")
            for rid in sorted(ids):
                self.gate.mark_unfinished(rid)
        except (OSError, SaveFailure, ValidationError, RecursionError,
                TypeError, ValueError, KeyError):
            self._note("receiver", "reopen_scan")

    def _health(self, channel, reason, sha=None):
        if len(self.health) >= 64:
            self.health_omitted += 1
            self.health.pop(0)
        known = channel if type(channel) is str and channel in self.channels else "receiver"
        self.health.append(HealthEntry(self.clock(), known, reason, sha))

    def _note(self, channel, reason, record=None):
        self.session.gap()
        sha = None
        if record is not None and reason != "ambiguous":
            sha = digest(json.dumps(record, sort_keys=True, separators=(",", ":")).encode())
        self._health(channel, reason, sha)
        self._drain_gate()

    def _drain_gate(self):
        """Close admission; a persistence failure must not abort the decision path."""
        try:
            self.gate.drain()  # drained in memory before the durable write
        except OSError:
            self._health("receiver", "gate_persist_failure")

    def verify_peer(self, channel, record):
        """Bind the raw channel to the trusted register before normalization."""
        if type(channel) is not str or channel not in self.channels or type(record) is not dict:
            return False
        if (record.get("source") != channel or
                record.get("source_epoch") != self.channels[channel]):
            return False
        return all(record.get(k) == v for k, v in self.session.binding.items())

    def ingest(self, channel, record, now_ns=None):
        now = self.clock() if now_ns is None else now_ns
        if not self.verify_peer(channel, record):
            self._note(channel, "ambiguous", record)
            return
        # Validate before the record is used for anything, including a
        # stop decision (fix 1.1). An invalid record is neither stored,
        # accepted, nor a heartbeat (R04, D55).
        try:
            validate(record)
        except (ValidationError, TypeError, KeyError, ValueError,
                RecursionError):
            self._note(channel, "ambiguous", record)
            return
        body = digest(json.dumps(record, sort_keys=True,
                                 separators=(",", ":")).encode("utf-8"))
        event_id = record["event_id"]
        # Ordering and duplicates are resolved before any queue capacity is
        # used (R05). R13 separates an identified-and-evaluated event from
        # its storage acknowledgement: _identified records the single
        # evaluation, _stored the durable acknowledgement.
        identified = self._identified.get(event_id)
        if identified == body:
            if event_id in self._stored:
                return  # an exact durable redelivery is free (R05)
            # A failed write can be retried once storage recovers. This is a
            # storage retry only: it never moves the watchdog, repeats policy
            # evaluation, changes the original timestamps or adds a new
            # unique event, and the historical gap stays closed to release.
            self._store_retry(channel, record)
            return
        if identified is not None:
            # R08: this event_id is already bound to a different body, so the
            # record is a conflict, not a retry. It is peer-bound and
            # schema-valid (checked above), so a foreign or malformed record
            # can never reach here and can never STOP this run (D55). Retain
            # the original (no overwrite, no new row, no acknowledgement),
            # distinguish the conflict as a coverage gap, and forward the
            # verified fact to the single rule engine so a critical conflict
            # keeps the same STOP priority as Session.ingest (D47).
            self.session.ingest(channel, record, now)
            self._note(channel, "ambiguous", record)
            return
        # Stop retaining identifiers after the cap. A bound fact must still
        # reach the same policy engine, without acknowledgement or heartbeat.
        if len(self._identified) >= self.limit:
            self.session.ingest(channel, record, now)
            if not self.gate.drained:
                self._note(channel, "event_limit")
            else:
                self._health(channel, "event_limit")
            return
        # A fresh event is identified once, then evaluated and acknowledged.
        self._identified[event_id] = body
        # The deadline of the previous message is checked before a new beat
        # is accepted; a late valid packet does not erase silence (R04). A
        # valid late critical fact is still accounted below.
        late = now - self.watchdog.beats.get(channel, now) > self.watchdog.budget_ns
        self._acknowledge(channel, record, now, late=late)
        if self.session.drained and not self.gate.drained:
            # Session.ingest marks a real gap (coverage_gap, sequence
            # jump, dropped, late or conflicting event) by returning
            # normally (R02, D14/D54). Propagate it to the shared gate
            # immediately instead of waiting for an exception.
            self._note(channel, "session_gap", record)

    def _acknowledge(self, channel, record, now, *, late):
        """Evaluate, acknowledge and durably store one fresh event (R01, R11).

        The single rule engine sees every peer-bound record even when the
        durable write could not be acknowledged: a verified critical fact
        keeps its STOP priority. Only the queue acknowledgement is withheld
        until the write succeeded, so a failed write is never a false
        acknowledgement and a past gap stays a gap.
        """
        # Evaluate before any storage or gate side effect: a failure there can
        # no longer skip the rule engine, so STOP priority survives (R01).
        self.accepted += 1
        self.watchdog.beat(channel, now)
        self.session.ingest(channel, record, now)
        if late:
            self._note(channel, "heartbeat", record)
        try:
            self.queue.append(record)
        except QueueFull:
            self._note(channel, "queue_full", record)
            return
        except SaveFailure:
            self._note(channel, "save_failure", record)
            return
        # R11: only a durable append is an acknowledged identity.
        self._stored.add(record["event_id"])

    def _store_retry(self, channel, record):
        """R13: retry only the durable write of an already-evaluated event.

        No watchdog beat, no repeated policy evaluation, no accepted bump, no
        restamped timestamp and no new unique event. A renewed failure is
        noted as a gap; the historical gap stays closed to release.
        """
        try:
            self.queue.append(record)
        except QueueFull:
            self._note(channel, "queue_full", record)
        except SaveFailure:
            self._note(channel, "save_failure", record)
        else:
            self._stored.add(record["event_id"])

    def heartbeat_check(self, now_ns=None):
        now = self.clock() if now_ns is None else now_ns
        for channel in self.watchdog.overdue(now):
            self._note(channel, "heartbeat")

    def seal(self, *, complete=True, verified=False, export_validated=False):
        """Binding final decision (D54). The shared gate is re-checked here.

        A missing final acknowledgement is recorded as a sticky session
        gap, so a later healthy ack cannot restore READY (R02). Read,
        truncate and sync failures lock the host before they propagate. The
        on-disk ordered material is re-checked against the ingest digest, so
        a same-length rewrite or reorder of the journal is caught (R06).
        """
        try:
            stats = self.queue.recover()
            if stats.torn_bytes or stats.committed != self.accepted:
                self._note("receiver", "lost")
            if not self.queue.intact():
                self._note("receiver", "tampered")
            # R12 / P2: at this binding decision the active journal must still
            # be the file an independent reader opens at the registered name.
            # A damaged row, an unsupported rotation, a missing file or an
            # inconsistent identity blocks review and closes admission while
            # preserving the evidence. R17: damage is labelled separately
            # from an unannounced path rotation.
            if stats.damaged:
                self._note("receiver", "damaged")
            if not self.queue.matches_path():
                self._note("receiver", "rotated")
        except (OSError, SaveFailure, QueueFull):
            # Preserve R07 for noncritical failures. A previously verified
            # STOP must still reach the caller even on failed recovery.
            self._note("receiver", "lost")
            critical = self.session.decide()
            if critical.action == STOP:
                return self._bind_to_gate(critical)
            raise
        if self.session.sealed != set(self.channels):
            self.session.gap()
        result = self.session.decide(complete=complete, verified=verified,
                                     export_validated=export_validated)
        return self._bind_to_gate(result)

    def _bind_to_gate(self, result):
        """Tie the outcome to the shared gate (D14, R03, R09, fix 1.4).

        A suspect or drained host never yields READY even when this run's
        own records are healthy; a critical fact keeps STOP priority on a
        closed host. A run affected by a past drain stays held on re-seal
        even after resolution reopened admission (R09), but a resolved old
        incident never re-closes a newly healthy host. The gate is re-checked
        here, at the binding decision, never earlier.
        """
        run_id = self.session.binding["run_id"]
        locked = self.gate.drained or run_id in self.gate.suspects()
        if locked or self.gate.was_affected(run_id):
            if result.action == STOP:
                result = Result(STOP, result.rules, locked)
            elif result.action == HOLD:
                result = Result(HOLD, result.rules, locked)
            else:  # READY on a suspect or affected host becomes a held gap
                result = Result(HOLD, tuple(sorted(
                    set(result.rules) | {RULES["coverage_gap"][0]})), locked)
            if locked:
                # Drain only while the host is actually locked; an affected
                # run on a resolved, healthy host is held without re-closing
                # admission for new work (R09).
                self._drain_gate()
        elif result.drain_host:
            self._drain_gate()
        return result

    def status(self):
        """Non-binding in-progress snapshot (fix 1.4). seal() is binding.

        status() never records a gap, never drains the shared gate and
        never moves the watchdog; it only previews the current decision.
        """
        preview = self.session.decide()
        return {"action": preview.action, "rules": preview.rules,
                "drain_host": preview.drain_host,
                "health": tuple(e.reason for e in self.health),
                "health_omitted": self.health_omitted,
                "gate_drained": self.gate.drained,
                "committed": self.queue.committed, "accepted": self.accepted}

    def close(self):
        self.queue.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
