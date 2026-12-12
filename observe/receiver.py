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
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns

from jsonschema.exceptions import ValidationError

from controller.policy import RULES, digest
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

    def __init__(self, *, state_path=None):
        self._open = set()
        self._suspects = set()
        self._affected = set()
        self._drained = False
        self.resolutions = []
        # Q2: optional persistent backing. state_path is the JSON file holding
        # the admission state and _lock_fd enforces a single owner. Both None
        # keep the original in-memory behaviour.
        self._state_path = None if state_path is None else Path(state_path)
        self._lock_fd = None
        self._closed = False

    def _persist(self):
        """Atomically write admission state before a mutating call returns.

        A crash mid-write leaves the last committed state or a temporary file
        that load ignores, so an interrupted write is never mistaken for valid
        state (P5 crash assumption: atomic rename plus a directory fsync).
        """
        if self._state_path is None or self._closed:
            return
        state = {"version": 1, "open": sorted(self._open),
                 "suspects": sorted(self._suspects),
                 "affected": sorted(self._affected), "drained": self._drained,
                 "resolutions": list(self.resolutions)}
        data = json.dumps(state, sort_keys=True).encode("utf-8")
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, self._state_path)
        directory = os.open(self._state_path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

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
            folder.mkdir(parents=True)
        elif not folder.is_dir():
            raise FileNotFoundError(f"no persistent host state at {folder}")
        gate = cls(state_path=folder / "host-state.json")
        lock_fd = os.open(folder / "host.lock", os.O_RDWR | os.O_CREAT, 0o600)
        gate._lock_fd = lock_fd
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(lock_fd)
            gate._lock_fd = None
            raise
        try:
            if create:
                gate._persist()  # provision an empty, clean state
            else:
                gate._load_state()
        except BaseException:
            gate.close()
            raise
        return gate

    def _load_state(self):
        """Reconcile persisted admission before returning a usable gate (P5).

        A run left open by the previous owner is unfinished: it becomes a
        suspect, is marked affected and blocks admission until it is accounted
        for. Missing, damaged or unverifiable state refuses instead of
        bootstrapping a fresh host.
        """
        try:
            state = json.loads(self._state_path.read_bytes())
        except (OSError, ValueError) as exc:
            self.close()
            raise RuntimeError("persistent host state is missing or unreadable") from exc
        if (not isinstance(state, dict) or state.get("version") != 1 or
                any(not isinstance(state.get(k), list)
                    for k in ("open", "suspects", "affected", "resolutions")) or
                type(state.get("drained")) is not bool):
            self.close()
            raise RuntimeError("persistent host state is damaged or unverifiable")
        self._open = set(state["open"])
        self._suspects = set(state["suspects"])
        self._affected = set(state["affected"])
        self._drained = state["drained"]
        self.resolutions = list(state["resolutions"])
        if self._open:
            self._suspects |= self._open
            self._affected |= self._open
            self._drained = True

    def close(self):
        """Idempotently release the owner lock; never clears admission state."""
        if self._closed:
            return
        self._closed = True
        if self._lock_fd is not None:
            try:
                fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(self._lock_fd)
            self._lock_fd = None

    def request(self, run_id):
        if self._closed or self._drained or run_id in self._open:
            return False
        self._open.add(run_id)
        self._persist()  # P5: admission is durable before it is acknowledged
        return True

    def account(self, run_id):
        if run_id not in self._open:
            return False
        self._open.discard(run_id)
        self._suspects.discard(run_id)
        self._persist()
        return True

    def drain(self):
        self._drained = True
        self._suspects |= self._open
        # R09: every run a drain catches open is affected, and that stays
        # remembered even after account() and resolve() reopen admission.
        self._affected |= self._open
        self._persist()

    def mark_unfinished(self, run_id):
        """Record a run left open by a previous session (P5 receiver restart).

        A restarted receiver reopening an unsealed journal cannot vouch for the
        earlier run: it becomes a suspect, is marked affected and admission
        closes until it is accounted for and the host explicitly resolved.
        """
        self._open.add(run_id)
        self._suspects.add(run_id)
        self._affected.add(run_id)
        self._drained = True
        self._persist()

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
        if not self._drained or self._open or self._suspects:
            return False
        self._drained = False
        self.resolutions.append(evidence)
        self._persist()  # P5: resolution and affected history stay durable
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
            # P5: a restarted receiver over a journal that already holds an
            # earlier run's records cannot vouch for that unsealed session.
            # Close admission and identify the old trusted run; only a new
            # queue file reopens a healthy host, never a new receiver here.
            self._close_on_reopen()

    def _close_on_reopen(self):
        """P5: close admission over a previous run's unsealed journal.

        A restarted receiver cannot vouch for records already committed by an
        earlier run. Each foreign run is recorded as an unfinished suspect and
        the shared gate is closed, so new work is refused until the old run is
        accounted for and the host explicitly resolved. The original bytes are
        preserved; nothing here truncates or rewrites the journal.
        """
        own = self.session.binding["run_id"]
        foreign = set()
        try:
            for record in self.queue.replay():
                if isinstance(record, dict):
                    rid = record.get("run_id")
                    if isinstance(rid, str) and rid != own:
                        foreign.add(rid)
        except (OSError, SaveFailure, ValueError, TypeError, KeyError):
            pass  # unreadable evidence is already handled by the open notes
        for rid in sorted(foreign):
            self.gate.mark_unfinished(rid)

    def _note(self, channel, reason, record=None):
        self.health.append(HealthEntry(
            at_ns=self.clock(), channel=channel, reason=reason,
            record_sha256=None if record is None else digest(json.dumps(
                record, sort_keys=True, separators=(",", ":")).encode("utf-8"))))
        self.session.gap()
        self.gate.drain()

    def verify_peer(self, channel, record):
        """Bind the raw channel to the trusted register before normalization."""
        if channel not in self.channels or type(record) is not dict:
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
        # A fresh event is identified once, then evaluated and acknowledged.
        self._identified[event_id] = body
        # The deadline of the previous message is checked before a new beat
        # is accepted; a late valid packet does not erase silence (R04). A
        # valid late critical fact is still accounted below.
        if now - self.watchdog.beats.get(channel, now) > self.watchdog.budget_ns:
            self._note(channel, "heartbeat", record)
        self._acknowledge(channel, record, now)
        if self.session.drained and not self.gate.drained:
            # Session.ingest marks a real gap (coverage_gap, sequence
            # jump, dropped, late or conflicting event) by returning
            # normally (R02, D14/D54). Propagate it to the shared gate
            # immediately instead of waiting for an exception.
            self._note(channel, "session_gap", record)

    def _acknowledge(self, channel, record, now):
        """Evaluate, acknowledge and durably store one fresh event (R01, R11).

        The single rule engine sees every peer-bound record even when the
        durable write could not be acknowledged: a verified critical fact
        keeps its STOP priority. Only the queue acknowledgement is withheld
        until the write succeeded, so a failed write is never a false
        acknowledgement and a past gap stays a gap.
        """
        try:
            self.queue.append(record)
            stored = True
        except QueueFull:
            self._note(channel, "queue_full", record)
            stored = False
        except SaveFailure:
            self._note(channel, "save_failure", record)
            stored = False
        self.accepted += 1
        self.watchdog.beat(channel, now)
        self.session.ingest(channel, record, now)
        if stored:
            # R11: only a durable append is an acknowledged identity. A write
            # that failed is not marked stored, so a transient failure is
            # stored once after repair instead of being swallowed as an
            # acknowledged duplicate.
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
            # R17: a row-limit or I/O failure during recovery is converted to
            # a sticky gap and a closed gate before it propagates, so critical
            # STOP priority is preserved and the evidence is never deleted.
            self._note("receiver", "lost")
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
                result = Result(STOP, result.rules, True)
            elif result.action == HOLD:
                result = Result(HOLD, result.rules, True)
            else:  # READY on a suspect or affected host becomes a held gap
                result = Result(HOLD, tuple(sorted(
                    set(result.rules) | {RULES["coverage_gap"][0]})), locked)
            if locked:
                # Drain only while the host is actually locked; an affected
                # run on a resolved, healthy host is held without re-closing
                # admission for new work (R09).
                self.gate.drain()
        elif result.drain_host:
            self.gate.drain()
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
                "gate_drained": self.gate.drained,
                "committed": self.queue.committed, "accepted": self.accepted}

    def close(self):
        self.queue.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False