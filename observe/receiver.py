"""Trusted receiver for the local lab: peer binding, durable queue, watchdog
and host gate. Implements the locally testable parts of backlog task 1.6
(D14, D39, D54, D55). Cluster delivery, the OTel relay and true peer
processes remain open work.

Every record is bound to the pre-registered channel register before any
normalization. Records that fail peer verification, exceed the queue bounds
or fail a durable write are noted in the health log, lock the session and
drain the host. Program stdout is never an input.
"""
import json
from dataclasses import dataclass
from time import monotonic_ns

from controller.policy import digest
from observe.decision import Session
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
    accounted for. Export approval stays a separate one-time right."""

    def __init__(self):
        self._open = set()
        self._suspects = set()
        self._drained = False
        self.resolutions = []

    def request(self, run_id):
        if self._drained or run_id in self._open:
            return False
        self._open.add(run_id)
        return True

    def account(self, run_id):
        if run_id not in self._open:
            return False
        self._open.discard(run_id)
        self._suspects.discard(run_id)
        return True

    def drain(self):
        self._drained = True
        self._suspects |= self._open

    def suspects(self):
        return tuple(sorted(self._suspects))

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
        self.queue = DurableQueue(queue_path, **queue_options)
        stats = self.queue.open()
        self.watchdog = Watchdog(budget_ns, clock)
        self.watchdog.register(self.channels, clock())
        self.gate = gate if gate is not None else HostGate()
        self.health = []
        self.accepted = 0
        if stats.torn_bytes:
            self._note("receiver", "lost")
        elif self.session.drained:
            self._note("receiver", "ambiguous")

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
        try:
            self.queue.append(record)
        except QueueFull:
            self._note(channel, "queue_full", record)
            return
        except SaveFailure:
            self._note(channel, "save_failure", record)
            return
        self.accepted += 1
        self.watchdog.beat(channel, now)
        self.session.ingest(channel, record, now)

    def heartbeat_check(self, now_ns=None):
        now = self.clock() if now_ns is None else now_ns
        for channel in self.watchdog.overdue(now):
            self._note(channel, "heartbeat")

    def seal(self, *, complete=True, verified=False, export_validated=False):
        """Final acknowledgement gate. A damaged or short queue locks export."""
        stats = self.queue.recover()
        if stats.torn_bytes or stats.committed != self.accepted:
            self._note("receiver", "lost")
        return self.session.decide(complete=complete, verified=verified,
                                   export_validated=export_validated)

    def close(self):
        self.queue.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False