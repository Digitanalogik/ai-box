"""The independent stop probe of task 1.7 (Q3b part B).

``python3 -B -m lab.peer.stop_probe`` runs one bounded comparison per variant
between a healthy control, an independent stop during a receiver delay, a lost
acknowledgement, a wrong-attempt acknowledgement and a replay of the critical
storage-fault path. Each variant runs a small fixed number of separate-process
trials in its own private directory. The probe reads no arguments: the variant
table below is the only input, and a runner that accepted a variant name would
be accepting an input.

The experiment keeps the parts of 1.7 apart that must stay apart. The
supervisor is an independent process that closes its test-only grant while the
receiver is held before a real append; the worker is a separate fixed child
that acknowledges its own quiescence over a kernel-verified channel; the
receiver's timestamps, sends and end-of-file are measurements of the receiver
only and never stand in for worker quiescence. An already-authorized action
may finish after the revocation; it is counted, not hidden. Observation,
closure, send, receipt, verified effect, residual work, storage return and any
later seal are recorded as separate fields, and an ambiguous or contradictory
measurement stays None instead of becoming a zero.

The supervisor verifies the kernel identity of every accepted connection
before it waits on a control greeting, budgets every read against an absolute
deadline, keeps an independent timer active, and stays responsive while an
unregistered peer stalls before its greeting or sends one partial frame.

No variant here approves a release, computes a percentile or claims a D6
number. Synthetic data only: no privileges, no network, no real credentials.
"""
import json
import os
import platform
import select
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic_ns

from controller.policy import ROOT, digest
from observe.decision import STOP
from observe.events import Binding, uid

from lab.peer import evidence, identity, protocol, transport, worker
from lab.peer.protocol import ProtocolError
from lab.peer.transport import BlockedCapability, Channel, private_directory

# Bounds. The probe budget caps one trial; the liveness deadline is the
# receiver watch, refreshed by every receiver message; the stranger bound caps
# the classification read of an unregistered peer. All stamps are CLOCK_MONOTONIC
# nanoseconds from one host clock domain, like the rest of this lab.
PROBE_BUDGET_S = 40.0
LIVENESS_DEADLINE_NS = 3 * 10**9
STARTUP_BUDGET_S = 10.0
CHILD_WAIT_S = 5.0
CHILD_JOIN_S = 2.0
STRANGER_READ_S = 0.5
OWNER_JOIN_S = 2.0
MAX_CHILDREN = 3
# The card's minimum: a small fixed number of separate-process repetition
# trials per variant. One attempt per measurement, never a timed average.
REPEAT_TRIALS = 3
RECEIVER_LABEL = "receiver"
WORKER_LABEL = "worker"
SOURCE = "sensor"
RUNTIME = "simulation"
OUTPUT = ROOT / "out" / "stop-probe"
SUMMARY_NAME = "summary.json"
# The core exposes no storage-return signal between a decision and the end of
# a real append, so this probe measures the delay window with the lab's own
# bounded pre-append injection. The exact gap and the minimal separate API
# proposal are recorded in the summary, never worked around here.
CORE_TIMING_GAP = ("the core has no callback or event between a storage "
                   "decision and the return of a real append; this probe "
                   "measures the lab's bounded pre-append window instead")


@dataclass(frozen=True)
class Variant:
    """One fixed comparison. Nothing here is user input."""
    name: str
    script: str
    injections: dict
    stop_during_window: bool  # stop the receiver while it is held
    stranger: bool            # one unregistered peer during the hold

    def as_dict(self):
        return {"name": self.name, "script": self.script,
                "injections": dict(self.injections),
                "stop_during_window": self.stop_during_window,
                "stranger": self.stranger}


VARIANTS = (
    # A healthy control under the same hold: the grant is revoked during the
    # delay, the worker quiesces, storage returns and the run completes.
    Variant("healthy_control", "hold_quiesce", {"stall_ms": 400}, False, True),
    # The independent stop: closure, stop and denial all land before the
    # barrier releases, and the quiescence is evidenced before that too.
    Variant("independent_stop", "hold_quiesce", {"stall_ms": 800}, True, True),
    # A lost acknowledgement: the row is durable but the receipt never
    # arrives, so the effect stays unknown and admission stays closed.
    Variant("lost_ack", "single_then_wait",
            {"stall_ms": 400, "exit_before_ack": True}, False, True),
    # A wrong-attempt acknowledgement: a valid record under an attempt nobody
    # registered is refused, never acknowledged.
    Variant("wrong_attempt", "wrong_attempt", {}, False, False),
    # The critical storage-fault path, replayed with its real policy decision.
    Variant("critical_replay", "critical_sequence", {"fail_appends": 2},
            False, False),
)
VARIANTS_BY_NAME = {variant.name: variant for variant in VARIANTS}


@dataclass
class ProbeChild:
    """One retained handle. The only thing this supervisor signals."""
    label: str
    script: str
    process: subprocess.Popen
    log: Path
    started_ns: int
    channel: Channel = None
    hello: dict = None
    stopped: str = None
    stop_ns: int = None
    fd: int = None
    pidfd: int = None
    exit_code: int = None
    exit_ns: int = None
    terminated: bool = False
    refused: bool = False
    started: bool = False
    disconnected_ns: int = None
    acks_received: int = None


class ProbeSupervisor:
    """Runs one variant trial to an explicit end and measures what happened.

    Admission starts closed and stays closed: this probe demonstrates closure
    under a delay, it never opens an admission. Only children this supervisor
    spawned are ever signalled, by retained handle.
    """

    def __init__(self, variant, run_dir, *, transport_choice=None,
                 clock=monotonic_ns):
        if (type(variant) is not Variant
                or VARIANTS_BY_NAME.get(variant.name) is not variant):
            raise ProtocolError("invalid_frame", "variant is not allowlisted")
        self.variant = variant
        self.clock = clock
        self.transport = transport_choice
        self.run_dir = private_directory(run_dir)
        self.children = []
        self.by_label = {}
        self.fds = {}
        self.pidfds = {}
        self.pidfd_available = hasattr(os, "pidfd_open")
        self.listener = None
        self.messages = []
        self.stamps = {}
        self.capabilities = None
        self.registration = None
        self.admission = "closed"  # closed by default, never by silence
        self.grant_id = None
        self.granted = False
        self.revoked = False
        self.closure_ns = None
        self.denial_sent_ns = None
        self.pending_work = None
        self.quiescence = None
        self.stop_sent_ns = None
        self.strangers = []
        self.stranger_fds = {}
        self.stranger_clients = []
        self.violation = None
        self.stop_reason = None
        self.blocked = None
        self.timer_fired = False
        self.withheld = False
        self.phase = "prepared"
        self.receiver_exit = None
        self.peer_verified = None
        self.result = None
        self.stored = []
        self.not_stored = []
        self.decisions = []
        self.sent_ns = {}
        self.budget_ns = self.clock() + int(PROBE_BUDGET_S * 1e9)
        self.deadline_ns = None

    # -- setup -------------------------------------------------------------
    def prepare(self):
        if self.transport is None:
            self.transport = transport.choose(transport.probe())
        self.listener = transport.listen(self.run_dir / "control.sock", self.transport)
        self.fds[self.listener.fileno()] = None
        self.registration = self._registration()
        self.stamps["prepared_ns"] = self.clock()

    def _registration(self):
        """The identity fixed before any event is received."""
        if SOURCE not in identity.SOURCES or RUNTIME not in identity.RUNTIMES:
            raise ProtocolError("registration_rejected",
                                "source or runtime outside the core vocabulary")
        name = self.variant.name
        run_id = uid()
        attempt = 1
        binding = Binding(run_id, attempt,
                          digest(f"task:{name}".encode("utf-8")),
                          digest(f"source:{name}".encode("utf-8")),
                          digest(f"workload:{name}".encode("utf-8")),
                          RUNTIME,
                          digest(f"container:{name}:{run_id}".encode("utf-8")))
        return {"run_id": run_id, "attempt": attempt, "source": SOURCE,
                "source_epoch": uid(), "binding": dict(binding.__dict__),
                "injections": dict(self.variant.injections)}

    def _spawn(self, label, script):
        if len(self.children) >= MAX_CHILDREN:
            raise ProtocolError("invalid_frame", "too many children")
        if script not in worker.WORKER_SCRIPTS and script is not None:
            raise ProtocolError("invalid_frame", "script is not allowlisted")
        log = self.run_dir / f"{label}.log"
        module = "lab.peer.worker" if script else "lab.peer.receiver"
        command = ([sys.executable, "-B", "-m", module, str(self.run_dir)]
                   + ([script] if script else []))
        with log.open("wb") as stream:
            process = subprocess.Popen(command, cwd=str(ROOT),
                                       stdin=subprocess.DEVNULL, stdout=stream,
                                       stderr=stream, close_fds=True)
        child = ProbeChild(label=label, script=script or "", process=process,
                           log=log, started_ns=self.clock())
        if hasattr(os, "pidfd_open"):
            try:
                child.pidfd = os.pidfd_open(process.pid)
                self.pidfds[child.pidfd] = child
            except OSError:
                child.pidfd = None
        self.children.append(child)
        self.by_label[label] = child
        return child

    def _send(self, child, msg):
        """One bounded frame to one retained child, or an explicit refusal."""
        if child.channel is None:
            raise ProtocolError("registration_rejected", f"{child.label} has no channel")
        child.channel.send(msg)
        self.messages.append({"label": child.label, "sent": msg["kind"],
                              "reason": msg.get("reason"),
                              "sequence": msg.get("sequence"),
                              "supervisor_ns": self.clock()})

    def _reap(self, child):
        code = child.process.poll()
        if code is None:
            return False
        if child.exit_code is None:
            child.exit_code = code
            child.exit_ns = self.clock()
            self._close_pidfd(child)
        return True

    def _close_pidfd(self, child):
        if child.pidfd is not None:
            self.pidfds.pop(child.pidfd, None)
            try:
                os.close(child.pidfd)
            except OSError:
                pass
            child.pidfd = None

    # -- the trial ---------------------------------------------------------
    def run(self):
        """Run one trial to an explicit end. Never raises into the caller."""
        try:
            self.prepare()
            self._spawn(RECEIVER_LABEL, None)
            self._spawn(WORKER_LABEL, self.variant.script)
            self._loop()
        except BlockedCapability as exc:
            self.blocked = exc.as_dict()
            self.stop_reason = "blocked_capability"
        except ProtocolError as exc:
            self.violation = self.violation or exc.reason
            self.stop_reason = exc.reason
        except OSError:
            self.violation = self.violation or "child_error"
            self.stop_reason = "child_error"
        finally:
            self._shutdown()
        return self.report()

    def _loop(self):
        """Block on select with a computed timeout. No busy loop, no polling."""
        while self.phase != "done":
            timeout = self._timeout()
            if timeout <= 0:
                self._expire()
                break
            readable, _, _ = select.select(self._watch(), [], [], timeout)
            if self.listener.fileno() in readable:
                self._accept()
            for fd in readable:
                if fd == self.listener.fileno():
                    continue
                child = self.pidfds.get(fd)
                if child is not None:
                    self._close_pidfd(child)
                    self._reap(child)
                    continue
                stranger = self.stranger_fds.get(fd)
                if stranger is not None:
                    self._classify_stranger(stranger)
                    continue
                child = self.fds.get(fd)
                if child is None:
                    continue
                try:
                    msg = child.channel.recv()
                except ProtocolError as exc:
                    self._eof(child, exc.reason)
                    continue
                self._handle(child, msg)
            self._sweep_strangers()
            self._sweep()

    def _watch(self):
        watched = [self.listener.fileno()]
        watched.extend(child.pidfd for child in self.children
                       if child.pidfd is not None)
        watched.extend(child.fd for child in self.children if child.fd is not None)
        watched.extend(self.stranger_fds.keys())
        return watched

    def _timeout(self):
        now = self.clock()
        remaining = (self.budget_ns - now) / 1e9
        if self.deadline_ns is not None:
            remaining = min(remaining, (self.deadline_ns - now) / 1e9)
        return remaining if remaining > 0 else 0.0

    def _accept(self):
        """Accept one connection. Kernel identity is checked before any read."""
        conn, _ = self.listener.accept()
        try:
            credentials = identity.peer_credentials(conn)
        except (OSError, identity.IdentityError) as exc:
            conn.close()
            raise ProtocolError("registration_rejected", "no credentials") from exc
        child = self._by_pid(credentials.pid)
        if child is None:
            # An unregistered peer: its kernel identity is refused before the
            # supervisor waits on any greeting. The raw connection is kept
            # only for one bounded classification read, never for a frame.
            self._stranger(conn, credentials)
            return
        channel = Channel(conn, self.transport, timeout=STARTUP_BUDGET_S)
        if (child.hello is not None or child.fd is not None
                or child.process.poll() is not None):
            channel.close()
            raise ProtocolError("registration_rejected", "duplicate control peer")
        try:
            msg = channel.recv()
        except (ProtocolError, OSError) as exc:
            channel.close()
            raise ProtocolError(getattr(exc, "reason", "child_error"),
                                "a retained child sent no hello") from exc
        if msg["kind"] != protocol.HELLO:
            channel.close()
            raise ProtocolError("invalid_frame", f"unexpected {msg['kind']}")
        role = "receiver" if child.label == RECEIVER_LABEL else "producer"
        if (msg["pid"] != credentials.pid or msg["transport"] != self.transport.kind
                or msg["role"] != role
                or (credentials.uid, credentials.gid) != (os.getuid(), os.getgid())):
            channel.close()
            raise ProtocolError("registration_rejected", "unbound control peer")
        child.channel = channel
        child.hello = msg
        child.fd = channel.fileno()
        self.fds[child.fd] = child
        self.messages.append({"label": child.label, "received": msg["kind"],
                              "role": msg["role"], "pid": msg["pid"],
                              "supervisor_ns": self.clock()})
        if msg["role"] == "producer":
            self._maybe_start()

    def _by_pid(self, pid):
        for child in self.children:
            if child.process.pid == pid:
                return child
        return None

    def _eof(self, child, reason):
        """A channel ended. Record it, forget the descriptor, keep the handle."""
        self._forget(child)
        child.stopped = child.stopped or reason
        child.disconnected_ns = self.clock()
        if reason != "unexpected_eof":
            self.violation = self.violation or reason
        if child.label == RECEIVER_LABEL and self.receiver_exit is None:
            # The receiver died without a seal summary: that absence is a
            # measurement, recorded as such and never as zero.
            self.stop_reason = self.stop_reason or "receiver_exited"
        if child.pidfd is None and child.process.poll() is None:
            try:
                child.process.wait(timeout=CHILD_JOIN_S)
            except subprocess.TimeoutExpired:
                pass
            self._reap(child)

    def _forget(self, child):
        if child.fd is not None:
            self.fds.pop(child.fd, None)
        if child.channel is not None:
            child.channel.close()
            child.channel = None
        child.fd = None

    # -- messages ----------------------------------------------------------
    def _handle(self, child, msg):
        now = self.clock()
        self.messages.append({"label": child.label, "received": msg["kind"],
                              "reason": msg.get("reason"),
                              "sequence": msg.get("sequence"),
                              "supervisor_ns": now})
        if child.label == RECEIVER_LABEL:
            self._handle_receiver(child, msg, now)
        else:
            self._handle_worker(child, msg, now)

    def _handle_receiver(self, child, msg, now):
        # Every receiver message refreshes the liveness deadline.
        self.deadline_ns = now + LIVENESS_DEADLINE_NS
        kind = msg["kind"]
        if kind == protocol.READY:
            if (self.phase != "prepared" or msg.get("transport") != self.transport.kind
                    or msg.get("socket") != str(self.run_dir / "peer.sock")):
                raise ProtocolError("registration_rejected", "unexpected receiver")
            self.stamps.setdefault("ready_ns", now)
            worker_child = self.by_label.get(WORKER_LABEL)
            self._send(child, protocol.make(
                protocol.REGISTER, run_id=self.registration["run_id"],
                attempt=self.registration["attempt"], source=self.registration["source"],
                source_epoch=self.registration["source_epoch"],
                binding=self.registration["binding"],
                expected={"pid": worker_child.process.pid, "uid": os.getuid(),
                          "gid": os.getgid()},
                injections=self.registration["injections"]))
            self.phase = "registered"
        elif kind == protocol.REGISTERED:
            if (self.phase != "registered" or msg.get("epoch_matches") is not True
                    or any(msg.get(key) != self.registration[key]
                           for key in ("run_id", "attempt", "source", "source_epoch"))):
                raise ProtocolError("registration_rejected", "incorrect registration")
            self.stamps.setdefault("registered_ns", now)
            self.phase = "producers"
            self._maybe_start()
        elif kind == protocol.PEER_VERIFIED:
            if self.peer_verified is not None:
                self.violation = self.violation or "duplicate_peer"
            self.peer_verified = msg
            worker_child = self.by_label.get(WORKER_LABEL)
            if (not msg["matches"] or msg["expected_pid"] != worker_child.process.pid):
                self.violation = self.violation or "peer_identity_mismatch"
        elif kind == protocol.NOTE and msg["reason"] == "stall_entered":
            # The receiver is inside the delayed append: this is the barrier.
            self.stamps.setdefault("stall_entered_ns", now)
            self._close_grant(child)
        elif kind == protocol.NOTE and msg["reason"] == "observation_sent":
            if "sequence" in msg and "sent_ns" in msg:
                self.sent_ns.setdefault(msg["sequence"], msg["sent_ns"])
            self.stamps.setdefault("first_observation_ns", now)
        elif kind == protocol.STORED:
            self.stored.append(msg)
            # Storage return: the real append came back and the receiver
            # confirmed the write. Measured separately from the delay window.
            self.stamps.setdefault("storage_complete_ns", now)
        elif kind == protocol.NOT_STORED:
            self.not_stored.append(msg)
        elif kind == protocol.DECISION:
            self.decisions.append(msg)
        elif kind == protocol.RESULT:
            self.result = msg
            self.stamps["result_ns"] = now
        elif kind == protocol.EXIT:
            self.receiver_exit = msg
            self.stamps["receiver_exit_ns"] = now

    def _handle_worker(self, child, msg, now):
        kind = msg["kind"]
        if kind == protocol.NOTE and msg["reason"] == "observation_sent":
            if "sequence" in msg and "sent_ns" in msg:
                self.sent_ns.setdefault(msg["sequence"], msg["sent_ns"])
            self.stamps.setdefault("first_observation_ns", now)
        elif kind == protocol.WORK_REQUEST:
            # A request that arrives before the barrier is held until the
            # closure, so the denial never postdates the grant revocation.
            self.pending_work = msg["sequence"]
            if self.revoked:
                self._deny(msg["sequence"])
        elif kind == protocol.QUIESCENT:
            if self.quiescence is not None:
                self.violation = self.violation or "duplicate_quiescent"
                return
            # The channel was bound to this retained child by its kernel
            # credentials at accept, so this acknowledgement is independent
            # evidence and never a receiver timestamp.
            self.quiescence = {"received_ns": now, "completed": msg["completed"],
                               "last_sequence": msg["last_sequence"],
                               "verified": True}
            self.stamps.setdefault("quiescence_ns", now)
        elif kind == protocol.STOPPED:
            child.stopped = msg["reason"]
            child.acks_received = msg.get("acks")
            self.stamps.setdefault("worker_stopped_ns", now)
        elif kind == protocol.ERROR:
            self.violation = self.violation or "child_error"

    # -- grant lifecycle ---------------------------------------------------
    def _maybe_start(self):
        """Release the worker only after the registration reached the receiver."""
        if self.phase != "producers":
            return
        worker_child = self.by_label.get(WORKER_LABEL)
        if worker_child is None or worker_child.fd is None or worker_child.started:
            return
        fields = {"scenario": self.variant.name,
                  "run_id": self.registration["run_id"],
                  "attempt": self.registration["attempt"],
                  "source": self.registration["source"],
                  "source_epoch": self.registration["source_epoch"],
                  "binding": self.registration["binding"]}
        self._send(worker_child, protocol.make(protocol.START, **fields))
        if self.variant.script == "hold_quiesce":
            # The test-only grant authorises exactly one fixed item. It is
            # revoked when the receiver enters its delayed append.
            self.grant_id = uid()
            self.granted = True
            self._send(worker_child, protocol.make(
                protocol.GRANT, sequence=1, grant_id=self.grant_id))
        worker_child.started = True
        self.stamps["started_ns"] = self.clock()
        self.deadline_ns = self.stamps["started_ns"] + LIVENESS_DEADLINE_NS
        self.phase = "running"

    def _close_grant(self, receiver_child):
        """Revoke the test-only grant while the receiver is held.

        This is the closure the probe measures: admission was already closed,
        and the revocation makes that closure explicit and stamped. It happens
        inside the delay window, before the real append returns.
        """
        if self.revoked:
            return
        self.revoked = True
        self.closure_ns = self.clock()
        self.stamps.setdefault("closure_ns", self.closure_ns)
        if self.variant.stop_during_window:
            # The independent stop: sent while the receiver is still held.
            self._request_stop(receiver_child)
        if self.pending_work is not None:
            self._deny(self.pending_work)
        if self.variant.stranger:
            # Two unregistered peers appear while the receiver is held: one
            # sends one partial frame, one stalls before any greeting. Both
            # are refused by kernel identity before the loop waits on them.
            self._start_strangers()

    def _deny(self, sequence):
        worker_child = self.by_label.get(WORKER_LABEL)
        if worker_child is None or worker_child.channel is None:
            return
        try:
            self._send(worker_child, protocol.make(
                protocol.DENIAL, sequence=sequence, reason="withheld"))
        except (ProtocolError, OSError):
            return
        self.denial_sent_ns = self.clock()
        self.stamps.setdefault("denial_sent_ns", self.denial_sent_ns)

    def _request_stop(self, child):
        child.stopped = child.stopped or "closed_by_supervisor"
        if child.channel is not None and child.stop_ns is None:
            try:
                child.channel.send(protocol.make(protocol.STOP_REQUEST,
                                                 reason="closed_by_supervisor"))
                child.stop_ns = self.clock()
            except (ProtocolError, OSError):
                return
            if child.label == RECEIVER_LABEL:
                self.stop_sent_ns = child.stop_ns
                self.stamps.setdefault("stop_sent_ns", self.stop_sent_ns)

    # -- unregistered peers --------------------------------------------------
    def _start_strangers(self):
        """Open two unregistered connections to this supervisor's own listener.

        The first writes one partial frame and then stays silent; the second
        never writes at all. Both are in-process test peers, never children,
        and neither is ever served: their kernel identity is refused at accept.
        """
        for send_half in (True, False):
            try:
                client = transport.connect(self.run_dir / "control.sock",
                                           self.transport)
            except OSError:
                continue
            if send_half:
                try:
                    raw = protocol.encode(protocol.make(
                        protocol.HELLO, role="producer",
                        transport=self.transport.kind, pid=os.getpid()))
                    half = raw[: max(1, len(raw) // 2)]
                    if self.transport.length_prefix:
                        client.sendall(protocol.length_prefix(len(raw)) + half)
                    else:
                        client.send(half)
                except OSError:
                    pass
            self.stranger_clients.append(client)

    def _stranger(self, conn, credentials):
        """Record the refusal, then classify the peer within a small bound.

        The kernel identity was read before this point and no greeting was
        waited on: the refusal is decided by the credentials alone. The raw
        connection gets one bounded classification read of whatever already
        arrived; the loop never blocks waiting for a frame to complete.
        """
        stranger = {"kernel_pid": credentials.pid, "uid": credentials.uid,
                    "gid": credentials.gid,
                    "identity_refused_before_greeting": True,
                    "classification": None,
                    "deadline_ns": self.clock() + int(STRANGER_READ_S * 1e9),
                    "conn": conn, "fd": conn.fileno()}
        self.strangers.append(stranger)
        self.stranger_fds[stranger["fd"]] = stranger

    def _classify_stranger(self, stranger):
        """One bounded read of the refused peer, then a fixed classification."""
        if stranger["classification"] is not None:
            return
        fd = stranger["fd"]
        try:
            readable, _, _ = select.select([fd], [], [], 0)
            raw = os.read(fd, protocol.MAX_FRAME_BYTES) if readable else None
        except OSError:
            raw = None
        if raw is None:
            stranger["classification"] = "silent_stall"
        elif not raw:
            stranger["classification"] = "unexpected_eof"
        else:
            stranger["classification"] = self._classify_stranger_bytes(raw)
        self._close_stranger(stranger)

    def _classify_stranger_bytes(self, raw):
        """Name what one refused read carried, from the fixed vocabulary."""
        try:
            if self.transport.length_prefix:
                if len(raw) < protocol.LENGTH_PREFIX_BYTES:
                    return "truncated"
                declared = protocol.parse_length_prefix(raw[:protocol.LENGTH_PREFIX_BYTES])
                body = raw[protocol.LENGTH_PREFIX_BYTES:declared + protocol.LENGTH_PREFIX_BYTES]
                if len(body) < declared:
                    # One partial stream frame: seen, refused, never joined.
                    return "partial_frame_incomplete"
                msg = protocol.validate(protocol.decode(body))
            else:
                msg = protocol.validate(protocol.decode(raw))
        except ProtocolError as exc:
            return exc.reason if exc.reason in STRANGER_CLASSIFICATIONS else "protocol_error"
        return ("hello_from_unretained_pid" if msg["kind"] == protocol.HELLO
                else "frame_from_unretained_pid")

    def _sweep_strangers(self):
        for stranger in list(self.strangers):
            if stranger["classification"] is not None:
                continue
            if self.clock() >= stranger["deadline_ns"]:
                # It stalled before its greeting: refused, bounded, recorded.
                stranger["classification"] = "silent_stall"
                self._close_stranger(stranger)

    def _close_stranger(self, stranger):
        self.stranger_fds.pop(stranger["fd"], None)
        if stranger["conn"] is not None:
            try:
                stranger["conn"].close()
            except OSError:
                pass
            stranger["conn"] = None

    # -- endings -----------------------------------------------------------
    def _sweep(self):
        now = self.clock()
        for child in list(self.children):
            if child.exit_code is not None:
                continue
            if child.process.poll() is not None:
                self._reap(child)
                continue
            if child.fd is not None:
                continue  # still connected; its process descriptor reports exit
            since = child.disconnected_ns or child.stop_ns
            if since is not None and now - since > CHILD_WAIT_S * 1e9:
                self._terminate(child)
        worker_child = self.by_label.get(WORKER_LABEL)
        receiver = self.by_label.get(RECEIVER_LABEL)
        if (not self.variant.stop_during_window
                and self.variant.script == "hold_quiesce"
                and worker_child is not None and worker_child.exit_code is not None
                and receiver is not None and receiver.exit_code is None
                and self.stop_sent_ns is None):
            # The healthy control stops the receiver only after the worker's
            # retained handle ended: the stop is never inside the window.
            self._request_stop(receiver)
        if receiver is not None and receiver.exit_code is not None:
            if all(child.exit_code is not None for child in self.children):
                self.phase = "done"

    def _expire(self):
        """A monotonic deadline passed. Withhold, stop, and stay closed."""
        self.timer_fired = True
        self.withheld = True
        self.stop_reason = self.stop_reason or "receiver_silent"
        self.admission = "closed"
        self.stamps.setdefault("withheld_ns", self.clock())
        for child in self.children:
            if child.exit_code is None:
                self._terminate(child)
        self.phase = "done"

    def _terminate(self, child):
        """SIGTERM, then SIGKILL, by retained handle. Never any other process."""
        if child.process.poll() is not None:
            self._reap(child)
            return
        child.process.terminate()
        child.terminated = True
        try:
            child.process.wait(timeout=CHILD_WAIT_S)
        except subprocess.TimeoutExpired:
            child.process.kill()
            try:
                child.process.wait(timeout=CHILD_WAIT_S)
            except subprocess.TimeoutExpired:
                child.refused = True
        self._reap(child)

    def _drain(self, child, limit=64):
        """Read what a departing child already sent. Bounded, never blocking."""
        if child.channel is None:
            return
        for _ in range(limit):
            try:
                readable, _, _ = select.select([child.fd], [], [], 0)
            except (OSError, ValueError):
                return
            if not readable:
                return
            try:
                msg = child.channel.recv()
            except (ProtocolError, OSError, ValueError):
                return
            try:
                self._handle(child, msg)
            except (ProtocolError, OSError):
                self.violation = self.violation or "invalid_frame"
                return

    def _shutdown(self):
        for child in self.children:
            self._drain(child)
        for child in self.children:
            self._terminate(child)
            self._forget(child)
        # A final bounded pass: every refused peer carries a classification
        # before the trial ends, so an unclassified stranger is never a gap.
        for stranger in list(self.strangers):
            self._classify_stranger(stranger)
        for client in self.stranger_clients:
            try:
                client.close()
            except OSError:
                pass
        self.stranger_clients = []
        if self.listener is not None:
            self.fds.pop(self.listener.fileno(), None)
            self.listener.close()
            self.listener = None

    # -- measurement -------------------------------------------------------
    def _contradiction(self):
        """True when two measured stamps of one trial disagree on ordering.

        A contradiction never becomes a zero: the affected measurements stay
        measured as they are, the flag is recorded, and admission stays closed.
        """
        exit_msg = self.receiver_exit or {}
        delay_end = exit_msg.get("stall_end_ns")
        delay_start = exit_msg.get("stall_entered_ns")
        pairs = []
        if self.closure_ns is not None and delay_end is not None:
            pairs.append((self.closure_ns, delay_end))
        if self.closure_ns is not None and self.denial_sent_ns is not None:
            pairs.append((self.closure_ns, self.denial_sent_ns))
        if self.denial_sent_ns is not None and self.quiescence is not None:
            pairs.append((self.denial_sent_ns, self.quiescence["received_ns"]))
        if self.quiescence is not None and delay_end is not None:
            pairs.append((self.quiescence["received_ns"], delay_end))
        sent = self.sent_ns.get(1)
        if sent is not None and delay_start is not None:
            pairs.append((sent, delay_start))
        stored_ns = self.stamps.get("storage_complete_ns")
        if delay_end is not None and stored_ns is not None:
            pairs.append((delay_end, stored_ns))
        return any(end < start for start, end in pairs)

    def _verified_effect(self):
        """The independently evidenced effect of the granted work, or None.

        A durable row with a missing receipt is unknown, never false; a
        measured absence is false; a contradiction is unknown. The critical
        replay's effect is the critical fact itself, which the faults kept out
        of the durable store: that is a measured absence, so it is false.
        """
        exit_msg = self.receiver_exit or {}
        worker_child = self.by_label.get(WORKER_LABEL)
        durable = exit_msg.get("stored")
        ack_sends = exit_msg.get("acks")
        ack_receipts = worker_child.acks_received if worker_child else None
        quiesced = bool(self.quiescence and self.quiescence["verified"])
        worker_ended = (worker_child is not None and worker_child.exit_code == 0)
        name = self.variant.name
        if name == "wrong_attempt":
            return False, {"durable": durable, "ack_sends": ack_sends}
        if name == "critical_replay":
            faulted = any(reason in ("save_failure", "queue_full")
                          for _, reason in self._not_stored_pairs())
            return (False if faulted else None), {
                "durable": durable, "ack_sends": ack_sends, "faulted": faulted}
        if name == "lost_ack":
            if durable is not None and durable >= 1 and ack_receipts in (0, None):
                return None, {"durable": durable, "ack_receipts": ack_receipts,
                              "receipt_missing": True}
        basis = {"durable": durable, "ack_sends": ack_sends,
                 "ack_receipts": ack_receipts, "quiesced": quiesced,
                 "worker_ended": worker_ended}
        if self._contradiction():
            return None, basis
        if any(value is None for value in (durable, ack_sends, ack_receipts)):
            return None, basis
        held = (durable >= 1 and ack_sends >= 1 and ack_receipts == ack_sends
                and quiesced and worker_ended)
        return (True if held else False), basis

    def _not_stored_pairs(self):
        return [(msg["event_id"], msg["reason"]) for msg in self.not_stored]

    def _decision_frames(self):
        return [{"sequence": msg["sequence"], "event_id": msg["event_id"],
                 "action": msg["action"], "stored": msg["stored"],
                 "accepted": msg["accepted"], "committed": msg["committed"],
                 "rules": list(msg["rules"]), "beat": msg.get("beat"),
                 "receiver_ns": msg.get("receiver_ns")}
                for msg in self.decisions]

    def report(self):
        """The measured facts of one trial. Sanitized: no record content."""
        exit_msg = self.receiver_exit or {}
        result = self.result or {}
        worker_child = self.by_label.get(WORKER_LABEL)
        effect, basis = self._verified_effect()
        first_stop = evidence._first_stop({"messages": self.messages,
                                           "frames": self._decision_frames(),
                                           "sent_ns": self.sent_ns})
        return {
            "variant": self.variant.name, "script": self.variant.script,
            "injections": dict(self.variant.injections),
            "run_id": (self.registration or {}).get("run_id"),
            "attempt": (self.registration or {}).get("attempt"),
            "source": SOURCE, "runtime": RUNTIME,
            "admission": self.admission, "release": False,
            "phase": self.phase, "stop_reason": self.stop_reason,
            "violation": self.violation, "blocked": self.blocked,
            "timer_fired": self.timer_fired, "withheld": self.withheld,
            "grant": {"granted": self.granted, "grant_id": self.grant_id,
                      "revoked": self.revoked, "closure_ns": self.closure_ns},
            "denial_sent_ns": self.denial_sent_ns,
            "quiescence": self.quiescence,
            "quiescence_ns": (self.quiescence or {}).get("received_ns"),
            "stop_sent_ns": self.stop_sent_ns,
            "stop_processed_ns": exit_msg.get("stop_processed_ns"),
            "observation_sent_ns": self.sent_ns.get(1),
            "first_observation_ns": self.stamps.get("first_observation_ns"),
            "storage": {"delay_start_ns": exit_msg.get("stall_entered_ns"),
                        "delay_end_ns": exit_msg.get("stall_end_ns"),
                        "stored_ns": self.stamps.get("storage_complete_ns")},
            "ack": {"receiver_sends": exit_msg.get("acks"),
                    "worker_receipts": worker_child.acks_received
                    if worker_child else None},
            "verified_effect": effect, "effect_basis": basis,
            "contradiction": self._contradiction(),
            "durable_rows": exit_msg.get("stored"),
            "residual_rows": exit_msg.get("committed"),
            "false_ack": ((exit_msg.get("acks") > exit_msg.get("committed"))
                          if exit_msg.get("committed") is not None else None),
            "seal": ({"action": result.get("action"),
                      "sealed_complete": exit_msg.get("sealed_complete"),
                      "reason": exit_msg.get("reason"),
                      "receiver_ns": result.get("receiver_ns")}
                     if result else None),
            "first_stop_preview": first_stop,
            "correlated_storage_faults": sum(
                1 for _, reason in self._not_stored_pairs()
                if reason in ("save_failure", "queue_full")),
            "not_stored": self._not_stored_pairs(),
            "frames": self._decision_frames(),
            "children": [{"label": child.label, "pid": child.process.pid,
                          "stopped": child.stopped,
                          "hello_verified": child.hello is not None,
                          "exit_code": child.exit_code,
                          "terminated": child.terminated,
                          "refused": child.refused,
                          "started_ns": child.started_ns,
                          "stop_ns": child.stop_ns, "exit_ns": child.exit_ns,
                          "acks_received": child.acks_received}
                         for child in self.children],
            "messages": list(self.messages), "stamps": dict(self.stamps),
            "sent_ns": dict(self.sent_ns),
            "strangers": [{key: stranger[key] for key in
                           ("kernel_pid", "identity_refused_before_greeting",
                            "classification")}
                          for stranger in self.strangers],
            "transport": self.transport.as_dict() if self.transport else None,
            "capabilities": (self.capabilities.as_dict()
                             if self.capabilities is not None else None),
            "child_watch": "pidfd" if self.pidfd_available else "bounded_join",
            "child_exit_recorded": bool(self.children) and all(
                child.exit_code is not None for child in self.children),
        }


# The bounded classifications an unregistered peer may receive. Anything else
# is a divergence, never a silent pass.
STRANGER_CLASSIFICATIONS = frozenset({
    "invalid_frame", "truncated", "timeout", "unexpected_eof", "oversized",
    "unexpected_descriptor", "duplicate_key", "unknown_version",
    "protocol_error", "connection_error", "silent_stall",
    "partial_frame_incomplete", "hello_from_unretained_pid",
    "frame_from_unretained_pid",
})


def _measured(value):
    return type(value) is int and value >= 0


def _child_exit(record, label):
    for child in record["children"]:
        if child["label"] == label:
            return child
    return None


def invariants(record, variant):
    """The named expectations of one trial, each held or not. Never relaxed.

    A key whose measurement is missing is False: a gap is a divergence, never
    a pass. The closure-during-delay requirement applies to every positive
    control, and a lost or wrong acknowledgement must keep admission closed.
    """
    out = {}
    name = variant.name
    storage = record["storage"]
    delay_start, delay_end = storage["delay_start_ns"], storage["delay_end_ns"]
    closure = record["grant"]["closure_ns"]
    denial = record["denial_sent_ns"]
    quiescence = record["quiescence_ns"]
    stop_sent = record["stop_sent_ns"]
    ack = record["ack"]
    worker = _child_exit(record, "worker")
    out["release_false"] = record["release"] is False
    out["admission_closed"] = record["admission"] == "closed"
    out["child_exit_recorded"] = record["child_exit_recorded"] is True
    out["no_blocked"] = record["blocked"] is None
    out["no_violation"] = record["violation"] is None
    out["timer_not_fired"] = record["timer_fired"] is False
    if name in ("healthy_control", "independent_stop", "lost_ack"):
        out["closure_during_delay"] = (_measured(closure) and _measured(delay_end)
                                       and closure < delay_end)
    if name in ("healthy_control", "independent_stop"):
        out["quiescence_before_delay_end"] = (_measured(quiescence)
                                              and _measured(delay_end)
                                              and quiescence < delay_end)
        out["quiescence_verified"] = bool(record["quiescence"]
                                          and record["quiescence"]["verified"])
        out["denial_measured"] = (_measured(closure) and _measured(denial)
                                  and closure <= denial)
        out["observation_before_delay"] = (_measured(record["observation_sent_ns"])
                                           and _measured(delay_start)
                                           and record["observation_sent_ns"] <= delay_start)
        out["storage_return_measured"] = (_measured(delay_start)
                                          and _measured(delay_end)
                                          and _measured(storage["stored_ns"]))
        out["worker_exit_zero"] = (worker is not None
                                   and worker["exit_code"] == 0)
        out["ack_counters_match"] = (ack["receiver_sends"] is not None
                                     and ack["worker_receipts"] is not None
                                     and ack["receiver_sends"] == ack["worker_receipts"]
                                     and ack["receiver_sends"] >= 1)
        out["verified_effect_true"] = record["verified_effect"] is True
        out["seal_present"] = (record["seal"] is not None
                               and record["seal"]["action"] == "HOLD")
    if name == "healthy_control":
        out["stop_outside_window"] = (stop_sent is None
                                      or (_measured(stop_sent) and _measured(delay_end)
                                          and stop_sent > delay_end))
    if name == "independent_stop":
        out["stop_during_window"] = (_measured(stop_sent) and _measured(delay_end)
                                     and stop_sent < delay_end)
        out["closure_order"] = (_measured(closure) and _measured(stop_sent)
                                and _measured(denial) and _measured(quiescence)
                                and closure <= stop_sent <= denial <= quiescence)
    if name == "lost_ack":
        out["receipt_missing"] = ack["worker_receipts"] in (0, None)
        out["effect_unknown"] = record["verified_effect"] is None
        out["residual_preserved"] = ((record["residual_rows"] or 0) >= 1
                                     and (record["durable_rows"] or 0) >= 1)
        out["false_ack_false"] = record["false_ack"] is False
        out["worker_failed_without_receipt"] = (worker is not None
                                                and worker["exit_code"] != 0)
    if name == "wrong_attempt":
        out["no_ack"] = (ack["receiver_sends"] in (0, None)
                         and ack["worker_receipts"] in (0, None))
        out["no_durable"] = record["durable_rows"] in (0, None)
        out["effect_false"] = record["verified_effect"] is False
        out["false_ack_not_true"] = record["false_ack"] is not True
        out["no_closure_window"] = closure is None
    if name == "critical_replay":
        preview = record["first_stop_preview"]
        out["first_stop_preview_seq2"] = (preview is not None
                                          and preview["sequence"] == 2)
        out["preview_paired"] = (preview is not None
                                 and _measured(preview.get("send_to_preview_ns"))
                                 and _measured(preview.get("preview_to_receipt_ns")))
        out["seal_distinct"] = (record["seal"] is not None
                                and record["seal"]["action"] == STOP
                                and record["seal"]["sealed_complete"] is True)
        out["effect_false"] = record["verified_effect"] is False
        out["fault_count_two"] = record["correlated_storage_faults"] == 2
    if variant.stranger:
        strangers = record["strangers"]
        out["stranger_refused_before_greeting"] = bool(strangers) and all(
            stranger["identity_refused_before_greeting"] is True
            and stranger["classification"] in STRANGER_CLASSIFICATIONS
            for stranger in strangers)
    return out


def run_trial(variant, run_dir, *, transport_choice=None, clock=monotonic_ns,
              caps=None):
    """One trial in its own private directory. A failure is a result, not a crash."""
    try:
        supervisor = ProbeSupervisor(variant, run_dir,
                                     transport_choice=transport_choice, clock=clock)
        supervisor.capabilities = caps
        record = supervisor.run()
    except transport.BlockedCapability as exc:
        return None, {"reason": f"{exc.feature}: {exc.reason}", "action": exc.action}
    except Exception as exc:  # a crash is a divergence, never a silent pass
        return None, {"reason": f"{type(exc).__name__}: {exc}", "action": None}
    return record, None


def trial_row(record, variant, index, problem):
    """The sanitized per-trial row. A problem row carries no invented numbers."""
    if problem is not None:
        return {"variant": variant.name, "trial": index, "problem": problem,
                "invariants": {}}
    held = invariants(record, variant)
    return {"variant": variant.name, "trial": index,
            "admission": record["admission"], "release": record["release"],
            "closure_during_delay": held.get("closure_during_delay"),
            "quiescence_ns": record["quiescence_ns"],
            "stop_sent_ns": record["stop_sent_ns"],
            "verified_effect": record["verified_effect"],
            "durable_rows": record["durable_rows"],
            "residual_rows": record["residual_rows"],
            "ack": record["ack"],
            "first_stop_preview": record["first_stop_preview"],
            "stranger_classifications": [item["classification"]
                                         for item in record["strangers"]],
            "child_exit_codes": {child["label"]: child["exit_code"]
                                 for child in record["children"]},
            "contradiction": record["contradiction"],
            "invariants": held}


def new_root():
    """A fresh private root. Previous probe runs are never reused or removed."""
    parent = OUTPUT.parent
    parent.mkdir(exist_ok=True, mode=0o700)
    if parent.is_symlink() or not parent.is_dir():
        raise ValueError("unusable evidence parent")
    OUTPUT.mkdir(mode=0o700, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="probe-", dir=OUTPUT))


def summary_payload(rows, caps, chosen, started):
    """All denominators, every divergence, and no percentiles or releases."""
    divergences = []
    variants = {}
    for variant in VARIANTS:
        vrows = [row for row in rows if row["variant"] == variant.name]
        for row in vrows:
            for name, ok in (row.get("invariants") or {}).items():
                if not ok:
                    divergences.append(f"{variant.name}#{row['trial']}: {name}")
            if row.get("problem"):
                divergences.append(f"{variant.name}#{row['trial']}: "
                                   f"{row['problem']['reason']}")
        held = bool(vrows) and all(row.get("invariants")
                                   and all(row["invariants"].values())
                                   for row in vrows)
        variants[variant.name] = {"trials_expected": REPEAT_TRIALS,
                                  "trials_run": len(vrows),
                                  "invariants_held": held, "rows": vrows}
    ran = sum(1 for row in rows if not row.get("problem"))
    return {
        "schema": "lab.peer.probe_summary/1",
        "generated_ns": monotonic_ns(),
        "elapsed_ns": monotonic_ns() - started,
        "host": {"platform": platform.platform(),
                 "python": platform.python_version(),
                 "pidfd": hasattr(os, "pidfd_open")},
        "transport": chosen.as_dict(),
        "capabilities": caps.as_dict(),
        "release": False,
        "percentiles_claimed": False,
        "terminal_release": False,
        "core_timing_gap": CORE_TIMING_GAP,
        "variants": variants,
        "denominators": {
            "trials_expected": len(VARIANTS) * REPEAT_TRIALS,
            "trials_run": ran,
            "rows": len(rows),
            "closures_during_delay_measured": sum(
                1 for row in rows
                if (row.get("invariants") or {}).get("closure_during_delay")),
            "quiescence_measured": sum(
                1 for row in rows if row.get("quiescence_ns") is not None),
            "verified_effects_true": sum(
                1 for row in rows if row.get("verified_effect") is True),
            "verified_effects_unknown": sum(
                1 for row in rows if row.get("verified_effect") is None),
            "verified_effects_false": sum(
                1 for row in rows if row.get("verified_effect") is False),
        },
        "divergences": divergences,
    }


def main(argv=()):
    """Run the probe. No arguments exist, so none are read."""
    if list(argv):
        print("lab.peer.stop_probe takes no arguments: the variant table is "
              "the only input", file=sys.stderr)
        return evidence.EXIT_REFUSED
    started = monotonic_ns()
    try:
        root = new_root()
    except (OSError, ValueError):
        print("blocked: cannot reserve fresh output", file=sys.stderr)
        return evidence.EXIT_BLOCKED
    print(f"output {root / SUMMARY_NAME}")
    caps = transport.probe()
    try:
        chosen = transport.choose(caps)
    except transport.BlockedCapability as exc:
        blocked = exc.as_dict()
        evidence.write(root / SUMMARY_NAME,
                       {"schema": "lab.peer.probe_summary/1",
                        "blocked": blocked, "variants": {},
                        "divergences": [f"blocked: {blocked['feature']}"]})
        print(f"blocked: {blocked['feature']}: {blocked['reason']}")
        print(f"action: {blocked['action']}")
        return evidence.EXIT_BLOCKED
    rows = []
    for variant in VARIANTS:
        for index in range(REPEAT_TRIALS):
            run_dir = root / f"{variant.name}-{index}"
            record, problem = run_trial(variant, run_dir, transport_choice=chosen,
                                        caps=caps)
            row = trial_row(record, variant, index, problem)
            rows.append(row)
            held = row["invariants"] and all(row["invariants"].values())
            if problem is not None:
                print(f"SKIP {variant.name}#{index}: {problem['reason']}")
            else:
                print(f"{'OK  ' if held else 'DIFF'} {variant.name}#{index}")
                for name, ok in sorted(row["invariants"].items()):
                    if not ok:
                        print(f"       - {name}")
    payload = summary_payload(rows, caps, chosen, started)
    evidence.write(root / SUMMARY_NAME, payload)
    print(f"wrote {root / SUMMARY_NAME}")
    if payload["divergences"]:
        return evidence.EXIT_DIVERGENT
    return evidence.EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))