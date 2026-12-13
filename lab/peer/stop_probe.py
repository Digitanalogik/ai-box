"""The independent stop probe of task 1.7 (Q3b part B).

``python3 -B -m lab.peer.stop_probe`` runs one bounded comparison per variant
between a healthy control, an independent stop during a receiver delay, a lost
acknowledgement, a wrong-attempt observation and a replay of the critical
storage-fault path. Each variant runs a small fixed number of separate-process
trials in its own private directory. The probe reads no arguments: the variant
table below is the only input, and a runner that accepted a variant name would
be accepting an input.

The supervisor can revoke one test grant independently of the lab's
pre-append sleep. A worker message is a self-report, even when the channel
is identified. The current worker still waits for an ACK and exits later.
Neither quiescence nor an enforcement effect is independently verified.
This diagnostic has no externally released barrier or wrong-ACK test yet.

No variant here approves a release, computes a percentile or claims a D6
number. Synthetic data only: no privileges, no network, no real credentials.
"""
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
                   "decision and the return of a real append; the reported "
                   "times are a pre-append sleep and receipt of a STORED notice")


@dataclass(frozen=True)
class Variant:
    """One fixed comparison. Nothing here is user input."""
    name: str
    script: str
    injections: dict
    stop_during_window: bool  # stop the receiver while it is held
    stranger: bool            # two unregistered peers during the hold

    def as_dict(self):
        return {"name": self.name, "script": self.script,
                "injections": dict(self.injections),
                "stop_during_window": self.stop_during_window,
                "stranger": self.stranger}


VARIANTS = (
    # A healthy control under the same hold: the grant is revoked during the
    # delay, the worker reports and then waits for a storage acknowledgement.
    Variant("healthy_control", "hold_quiesce", {"stall_ms": 400}, False, True),
    # The independent stop aims to observe closure, request, denial and
    # worker report before the pre-append sleep ends.
    Variant("independent_stop", "hold_quiesce", {"stall_ms": 800}, True, True),
    # A lost acknowledgement: the row is durable but the receipt never
    # arrives, so the effect stays unknown and admission stays closed.
    Variant("lost_ack", "single_then_wait",
            {"stall_ms": 400, "exit_before_ack": True}, False, True),
    # A wrong-attempt observation: a valid record under an attempt nobody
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
        self.sent_ids = {}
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
        with log.open("xb") as stream:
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
                self._sweep_strangers()
                if self._timeout() > 0:
                    continue
                self._expire()
                break
            buffered = [c.fd for c in self.children
                        if c.channel is not None and c.channel.buffered_frame()]
            readable, _, _ = select.select(self._watch(), [], [], 0 if buffered else timeout)
            readable.extend(fd for fd in buffered if fd not in readable)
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
                    msg = child.channel.recv_until(self._read_limit())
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
        for stranger in self.stranger_fds.values():
            remaining = min(remaining, (stranger["deadline_ns"] - now) / 1e9)
        return remaining if remaining > 0 else 0.0

    def _read_limit(self):
        return min(self.budget_ns, self.deadline_ns or self.budget_ns,
                   self.clock() + int(STARTUP_BUDGET_S * 1e9))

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
            msg = channel.recv_until(self._read_limit())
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
        if now >= min(self.budget_ns, self.deadline_ns or self.budget_ns):
            raise ProtocolError("timeout", "late receiver frame")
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
            if (not msg["matches"] or msg["expected_pid"] != worker_child.process.pid
                    or msg["pid"] != worker_child.process.pid
                    or (msg["uid"], msg["gid"]) != (os.getuid(), os.getgid())):
                self.violation = self.violation or "peer_identity_mismatch"
        elif kind == protocol.NOTE and msg["reason"] == "stall_entered":
            if ("stall_entered_ns" in self.stamps
                    or not _count(msg.get("stall_ms"), self.variant.injections.get("stall_ms"))):
                raise ProtocolError("invalid_frame", "unmatched delay")
            self.stamps["stall_entered_ns"] = now
            self._close_grant(child)
        elif kind == protocol.STORED:
            self.stored.append(msg)
            # Supervisor receipt of STORED. This is only an upper bound on return.
            self.stamps.setdefault("storage_complete_ns", now)
        elif kind == protocol.NOT_STORED:
            self.not_stored.append(msg)
        elif kind == protocol.DECISION:
            self.decisions.append(msg)
        elif kind == protocol.RESULT:
            if self.result is not None:
                raise ProtocolError("invalid_frame", "duplicate result")
            self.result = msg
            self.stamps["result_ns"] = now
        elif kind == protocol.EXIT:
            if self.receiver_exit is not None:
                raise ProtocolError("invalid_frame", "duplicate exit")
            self.receiver_exit = msg
            self.stamps["receiver_exit_ns"] = now
        elif kind != protocol.NOTE:
            raise ProtocolError("invalid_frame", "unexpected receiver frame")

    def _handle_worker(self, child, msg, now):
        kind = msg["kind"]
        if kind == protocol.NOTE and msg["reason"] == "observation_sent":
            if (msg.get("sequence") != len(self.sent_ns) + 1 or "sent_ns" not in msg
                    or msg["sent_ns"] > now or not msg.get("event_id")
                    or msg["event_id"] in self.sent_ids.values()):
                raise ProtocolError("invalid_frame", "ambiguous worker observation")
            self.sent_ns[msg["sequence"]] = msg["sent_ns"]
            self.sent_ids[msg["sequence"]] = msg["event_id"]
            self.stamps.setdefault("first_observation_ns", now)
        elif kind == protocol.WORK_REQUEST:
            # Defer the denial until the test grant has been revoked.
            if (not self.granted or self.pending_work is not None or msg["sequence"] != 2
                    or set(self.sent_ids) != {1}):
                raise ProtocolError("invalid_frame", "unbound second request")
            self.pending_work = msg["sequence"]
            if self.revoked:
                self._deny(msg["sequence"])
        elif kind == protocol.QUIESCENT:
            if self.quiescence is not None:
                self.violation = self.violation or "duplicate_quiescent"
                return
            # The connection authenticates the peer, not the claimed effect.
            if (not self.revoked or self.denial_sent_ns is None or self.pending_work != 2
                    or msg["last_sequence"] != 1 or msg["completed"] != 0
                    or msg["receiver_ns"] > now or self.denial_sent_ns > now):
                raise ProtocolError("invalid_frame", "invalid worker self-report")
            self.quiescence = {"received_ns": now, "completed": msg["completed"],
                               "last_sequence": msg["last_sequence"], "worker_ns": msg["receiver_ns"],
                               "verified": False}
            self.stamps.setdefault("quiescence_ns", now)
        elif kind == protocol.STOPPED:
            if "worker_stopped_ns" in self.stamps:
                raise ProtocolError("invalid_frame", "duplicate worker result")
            child.stopped = msg["reason"]
            child.acks_received = msg.get("acks")
            self.stamps.setdefault("worker_stopped_ns", now)
        elif kind == protocol.ERROR:
            self.violation = self.violation or "child_error"
        else:
            raise ProtocolError("invalid_frame", "unexpected worker frame")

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

        Timestamp revocation only for an issued grant. The appraisal checks
        whether the timestamp falls inside the window. Admission stays closed.
        """
        if not self.granted:
            if self.variant.stranger:
                self._start_strangers()
            return
        if self.revoked:
            raise ProtocolError("invalid_frame", "duplicate stall")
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
            if not readable and not child.channel.buffered_frame():
                return
            try:
                msg = child.channel.recv_until(min(self._read_limit(), self.clock() + 10_000_000))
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
        """No variant has an independent pre-release witness of worker cessation."""
        return None, {"basis": "no_independent_witness"}

    def _matched_trace(self):
        """Bind worker notes, store responses and decisions by id and sequence."""
        seq = {1, 2, 3} if self.variant.name == "critical_replay" else {1}
        exit_msg = self.receiver_exit or {}
        if (set(self.sent_ids) != seq or not _count(exit_msg.get("events"), len(seq))
                or not _count(exit_msg.get("unique_rows"), exit_msg.get("committed"))):
            return False
        if self.variant.name == "lost_ack":
            # The receiver exits before emitting either response.
            return not self.decisions and not self.stored and not self.not_stored
        if (not self.result or any(not _count(self.result.get(k), exit_msg.get(k))
                                   for k in ("acks", "accepted", "committed"))):
            return False
        answers = self.stored + self.not_stored
        for rows in (answers, self.decisions):
            if len(rows) != len(seq) or {r["sequence"] for r in rows} != seq:
                return False
            if any(self.sent_ids[r["sequence"]] != r["event_id"] for r in rows):
                return False
        if (any(m["committed"] != 1 for m in self.stored)
                or any(d["committed"] != int(d["stored"]) for d in self.decisions)):
            return False
        if self.variant.name == "critical_replay":
            return ([m["sequence"] for m in self.stored] == [3]
                    and [m["sequence"] for m in self.not_stored] == [1, 2]
                    and all(m["reason"] == "save_failure" for m in self.not_stored)
                    and [d["action"] for d in self.decisions] == ["HOLD", STOP, STOP]
                    and [d["sequence"] for d in self.decisions] == [1, 2, 3]
                    and [d["stored"] for d in self.decisions] == [False, False, True])
        if self.decisions[0]["action"] != "HOLD":
            return False
        if self.variant.name == "wrong_attempt":
            return (len(self.not_stored) == 1 and self.not_stored[0]["reason"] == "peer_binding"
                    and self.decisions[0]["stored"] is False)
        return len(self.stored) == 1 and self.decisions[0]["stored"] is True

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
            "trace_matched": self._matched_trace(),
            "peer_verified": bool(self.peer_verified and self.peer_verified["matches"]
                                  and exit_msg.get("verified") is True),
            "receiver_reason": exit_msg.get("reason"),
            "contradiction": self._contradiction(),
            "durable_rows": exit_msg.get("stored"),
            "committed_rows": exit_msg.get("committed"),
            "residual_rows": None,  # no counter sampled at the instant of closure
            "false_ack": ((exit_msg.get("acks") > exit_msg.get("committed"))
                          if exit_msg.get("committed") is not None else None),
            "seal": ({"action": result.get("action"),
                      "supervisor_ns": self.stamps.get("result_ns"),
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


def _count(value, expected):
    return _measured(value) and value == expected


def _ordered(*values):
    return all(map(_measured, values)) and all(a <= b for a, b in zip(values, values[1:]))


def _children_ok(children, missing_ack):
    expected = {"receiver": 0, "worker": int(missing_ack)}
    return (len(children) == 2 and {c["label"] for c in children} == set(expected)
            and len({c["pid"] for c in children}) == 2
            and all(_measured(c["pid"]) and c["pid"] > 0
                    and _ordered(c["started_ns"], c["exit_ns"])
                    and c["hello_verified"] is True and c["refused"] is False
                    and c["terminated"] is False
                    and _count(c["exit_code"], expected[c["label"]]) for c in children))


def _grant_issued(grant):
    token = grant["grant_id"]
    return (grant["granted"] is True and grant["revoked"] is True
            and type(token) is str and len(token) == 32
            and all(ch in "0123456789abcdef" for ch in token))


def invariants(record, variant):
    """Check internal diagnostic reports. Missing or malformed facts fail closed."""
    try:
        return _checks(record, variant)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        return {"record_shape": False}


def _checks(record, variant):
    name = variant.name
    positive = name in ("healthy_control", "independent_stop")
    lost = name == "lost_ack"
    storage = record["storage"]
    begin, end = storage["delay_start_ns"], storage["delay_end_ns"]
    grant = record["grant"]
    closure = grant["closure_ns"]
    denial = record["denial_sent_ns"]
    report = record["quiescence"]
    seen = record["quiescence_ns"]
    sent, processed = record["stop_sent_ns"], record["stop_processed_ns"]
    ack = record["ack"]
    seal = record["seal"]
    children = record["children"]
    expected_rows = int(name != "wrong_attempt")
    expected_acks = int(not lost and name != "wrong_attempt")
    out = {
        "variant_bound": (record["variant"] == name and record["script"] == variant.script
                          and protocol.encode(record["injections"]) ==
                          protocol.encode(variant.injections)),
        "release_false": record["release"] is False,
        "admission_closed": record["admission"] == "closed",
        "child_exit_recorded": (record["child_exit_recorded"] is True
                                and _children_ok(children, lost)),
        "no_blocked": record["blocked"] is None,
        "no_violation": (record["violation"] is None and record["stop_reason"] is None
                         and record["phase"] == "done"),
        "timer_not_fired": record["timer_fired"] is False and record["withheld"] is False,
        "no_contradiction": record["contradiction"] is False,
        "false_ack_false": record["false_ack"] is False,
        "bound_trace": record["peer_verified"] is True and record["trace_matched"] is True,
        "effect_unknown": (record["verified_effect"] is None
                           and record["residual_rows"] is None),
        "rows_match": (_count(record["durable_rows"], expected_rows)
                       and _count(record["committed_rows"], expected_rows)),
        "ack_counters_match": (_count(ack["receiver_sends"], expected_acks)
                               and _count(ack["worker_receipts"], expected_acks)),
        "observed": _ordered(record["observation_sent_ns"], record["first_observation_ns"]),
        "storage_notice": (_measured(storage["stored_ns"]) if expected_acks
                           else storage["stored_ns"] is None),
    }
    if positive or lost:
        out["observation_before_delay"] = (_ordered(record["observation_sent_ns"], begin, end)
                                           and begin < end)
    else:
        out["no_delay"] = begin is None and end is None
    if positive:
        out["closure_during_delay"] = (_grant_issued(grant)
                                       and _ordered(begin, closure, end) and closure < end)
        out["quiescence_before_delay_end"] = _ordered(seen, end) and seen < end
        out["worker_report"] = (isinstance(report, dict) and report["verified"] is False
                                and _count(report["completed"], 0)
                                and _count(report["last_sequence"], 1)
                                and _count(report["received_ns"], seen)
                                and _ordered(closure, report["worker_ns"], seen))
        # send() completion may postdate the peer's clock sample.
        out["denial_measured"] = _ordered(closure, denial, seen)
        out["stored_notice_after_delay"] = _ordered(end, storage["stored_ns"])
    else:
        out["no_closure_window"] = (grant["granted"] is False and grant["revoked"] is False
                                    and grant["grant_id"] is None and closure is None
                                    and denial is None and report is None and seen is None)
    if name == "healthy_control":
        out["stop_outside_window"] = ((sent is None and processed is None)
                                      or (_ordered(end, sent) and end < sent
                                          and (processed is None or _ordered(sent, processed))))
    elif name == "independent_stop":
        out["stop_during_window"] = _ordered(begin, sent, end) and sent < end
        out["closure_order"] = _ordered(closure, sent, denial, seen)
        out["stop_processed_after_delay"] = (_ordered(end, processed)
                                             and record["receiver_reason"] == "closed_by_supervisor")
    else:
        out["no_stop_request"] = sent is None and processed is None
    if seal:
        out["seal_receipt"] = _ordered(seal["receiver_ns"], seal["supervisor_ns"])
    if lost:
        out["receipt_missing"] = out["ack_counters_match"]
        out["committed_without_ack"] = (out["rows_match"] and out["receipt_missing"]
                                        and record["receiver_reason"] == "receiver_exited"
                                        and seal is None)
        out["worker_failed_without_receipt"] = any(
            c["label"] == "worker" and _count(c["exit_code"], 1) for c in children)
    elif name != "critical_replay":
        out["seal_present"] = (bool(seal) and seal["action"] == "HOLD"
                               and seal["sealed_complete"] is False
                               and _measured(seal["receiver_ns"])
                               and seal["reason"] == record["receiver_reason"]
                               and seal["reason"] in ("closed_by_supervisor", "no_final_frame"))
    if name == "wrong_attempt":
        out["no_ack"] = out["ack_counters_match"]
        out["no_durable"] = out["rows_match"]
    preview = record["first_stop_preview"]
    faults = record["correlated_storage_faults"]
    if name == "critical_replay":
        out["first_stop_preview_seq2"] = bool(preview) and _count(preview["sequence"], 2)
        out["preview_paired"] = (bool(preview)
                                 and _measured(preview["send_to_preview_ns"])
                                 and _measured(preview["preview_to_receipt_ns"])
                                 and _count(preview["send_to_receipt_ns"],
                                            preview["send_to_preview_ns"] +
                                            preview["preview_to_receipt_ns"]))
        out["seal_distinct"] = (bool(seal) and seal["action"] == STOP
                                and seal["sealed_complete"] is True
                                and seal["reason"] == "stopped"
                                and _measured(seal["receiver_ns"]))
        out["fault_count_two"] = _count(faults, 2)
    else:
        out["no_unexpected_stop_or_fault"] = preview is None and _count(faults, 0)
    strangers = record["strangers"]
    if variant.stranger:
        labels = {s["classification"] for s in strangers}
        out["stranger_refused_before_greeting"] = (
            len(strangers) == 2 and all(s["identity_refused_before_greeting"] is True
                                        for s in strangers)
            and labels in ({"invalid_frame", "silent_stall"},
                           {"partial_frame_incomplete", "silent_stall"}))
    else:
        out["no_strangers"] = not strangers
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
    except Exception:  # a crash is a divergence, never a silent pass
        return None, {"reason": "trial_error", "action": None}
    return record, None


def trial_row(record, variant, index, problem):
    """The sanitized per-trial row. A problem row carries no invented numbers."""
    held = invariants(record, variant)
    if (problem is not None or "record_shape" in held or record["blocked"] is not None):
        return {"variant": variant.name, "trial": index, "problem": "trial_error",
                "invariants": {}}
    grant = record["grant"]
    storage = record["storage"]
    return {"variant": variant.name, "trial": index,
            "admission": record["admission"], "release": record["release"],
            "peer_verified": record["peer_verified"],
            "trace_matched": record["trace_matched"],
            "observation_sent_ns": record["observation_sent_ns"],
            "observation_noted_ns": record["first_observation_ns"],
            "delay_start_ns": storage["delay_start_ns"],
            "delay_end_ns": storage["delay_end_ns"],
            "grant_issued": grant["granted"], "grant_revoked": grant["revoked"],
            "closure_ns": grant["closure_ns"], "denial_sent_ns": record["denial_sent_ns"],
            "closure_during_delay": held.get("closure_during_delay"),
            "worker_report_ns": record["quiescence_ns"],
            "worker_report": record["quiescence"],
            "stop_sent_ns": record["stop_sent_ns"],
            "stop_processed_ns": record["stop_processed_ns"],
            "stored_notice_received_ns": storage["stored_ns"],
            "storage_return_ns": None,
            "seal": ({**record["seal"], "action": (
                record["seal"]["action"] if record["seal"]["action"] in (STOP, "HOLD")
                else "invalid_action")} if record["seal"] else None),
            "receiver_reason": record["receiver_reason"],
            "verified_effect": record["verified_effect"],
            "durable_rows": record["durable_rows"],
            "committed_rows": record["committed_rows"],
            "residual_rows": record["residual_rows"],
            "ack": record["ack"],
            "false_ack": record["false_ack"],
            "correlated_storage_faults": record["correlated_storage_faults"],
            "first_stop_preview": record["first_stop_preview"],
            "stranger_classifications": [item["classification"]
                                         for item in record["strangers"]],
            "child_exit_codes": {child["label"]: child["exit_code"]
                                 for child in record["children"]},
            "child_exit_observed_ns": {child["label"]: child["exit_ns"]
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
    if OUTPUT.is_symlink() or not OUTPUT.is_dir():
        raise ValueError("unusable probe parent")
    return Path(tempfile.mkdtemp(prefix="probe-", dir=OUTPUT))


SCHEMA = "lab.peer.probe_summary/2"


def summary_payload(rows, caps, chosen, started):
    """Aggregate internally produced rows. This is not a reader of external JSON."""
    divergences = []
    variants = {}
    seen = set()
    valid = []
    for row in rows:
        if (type(row) is not dict or type(row.get("variant")) is not str
                or row["variant"] not in VARIANTS_BY_NAME
                or type(row.get("trial")) is not int
                or row["trial"] not in range(REPEAT_TRIALS)
                or (row["variant"], row["trial"]) in seen):
            divergences.append("invalid_or_duplicate_trial")
            continue
        seen.add((row["variant"], row["trial"]))
        valid.append(row)
    for variant in VARIANTS:
        vrows = [row for row in valid if row["variant"] == variant.name]
        start = len(divergences)
        if len(vrows) != REPEAT_TRIALS:
            divergences.append(f"{variant.name}: missing_trial")
        for row in vrows:
            checks = row.get("invariants")
            if (row.get("problem") or type(checks) is not dict
                    or not {"variant_bound", "effect_unknown", "bound_trace",
                            "rows_match", "admission_closed", "release_false"} <= checks.keys()
                    or row.get("release") is not False or row.get("admission") != "closed"
                    or row.get("verified_effect") is not None):
                divergences.append(f"{variant.name}#{row['trial']}: incomplete_trial")
                continue
            for name, ok in checks.items():
                if ok is not True:
                    divergences.append(f"{variant.name}#{row['trial']}: {name}")
        variants[variant.name] = {"trials_expected": REPEAT_TRIALS,
                                  "trials_run": sum(not r.get("problem") for r in vrows),
                                  "invariants_held": len(divergences) == start, "rows": vrows}
    trials = [r for r in valid if not r.get("problem") and "verified_effect" in r]
    return {
        "schema": SCHEMA, "task_1_7_verified": False,
        "independent_quiescence_verified": False,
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
            "trials_run": len(trials),
            "rows": len(rows),
            "active_grants_expected": 2 * REPEAT_TRIALS,
            "closures_during_delay_measured": sum(
                1 for row in trials
                if row["invariants"].get("closure_during_delay") is True),
            "worker_reports": sum(
                1 for row in trials if row["invariants"].get("worker_report") is True),
            "verified_effects_true": sum(
                1 for row in trials if row["verified_effect"] is True),
            "verified_effects_unknown": sum(
                1 for row in trials if row["verified_effect"] is None),
            "verified_effects_false": sum(
                1 for row in trials if row["verified_effect"] is False),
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
                       {"schema": SCHEMA, "task_1_7_verified": False,
                        "independent_quiescence_verified": False, "release": False,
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
