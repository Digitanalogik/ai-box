"""The independent exit probe of the Q3c card (task 1.7 follow-up).

``python3 -B -m lab.peer.exit_probe`` runs one bounded comparison per variant
between a barrier-held write that is permitted after an observed clean worker
exit, the same barrier cancelled against a worker that stays alive, a report
that contradicts the measured acknowledgements, a partial frame from the
registered peer, and the three delegated failure shapes (a lost
acknowledgement, a critical storage-fault replay and a wrong-attempt
observation). Each variant runs a small fixed number of separate-process
trials in its own private directory. The probe reads no arguments: the variant
table below is the only input.

The supervisor observes the worker's exact exit through a retained child
handle with a verified exit status, by pidfd when available and by a bounded
join otherwise. A send, a self-report, a socket EOF and a receiver exit are
not exit witnesses and are never counted as one. The held write proceeds only
after the supervisor's own clock shows that exit; a cancelled write leaves no
row and no acknowledgement, and an uncertain operation never grants new work
nor counts as a measured success.

No variant here approves a release, computes a percentile, claims a D6 number,
claims containment or claims a live effect. Synthetic data only: no
privileges, no network, no real credentials.
"""
import os
import platform
import select
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns

from controller.policy import ROOT, digest
from observe.decision import STOP
from observe.events import Binding, uid

from lab.peer import evidence, exit_worker, identity, protocol, transport, worker
from lab.peer.exit_worker import EXIT_WORKER_SCRIPTS
from lab.peer.protocol import ProtocolError
from lab.peer.transport import BlockedCapability, Channel, private_directory

# Bounds. The probe budget caps one trial; the liveness deadline is the
# receiver watch, refreshed by every receiver message; the exit watch is the
# bounded window in which a reported worker must be observed to exit. All
# stamps are CLOCK_MONOTONIC nanoseconds from one host clock domain.
PROBE_BUDGET_S = 60.0
LIVENESS_DEADLINE_NS = 3 * 10**9
STARTUP_BUDGET_S = 10.0
CHILD_WAIT_S = 5.0
CHILD_JOIN_S = 2.0
EXIT_WATCH_S = 1.5
MAX_CHILDREN = 2
# The card's minimum: a small fixed number of separate-process repetition
# trials per variant. One attempt per measurement, never a timed average.
REPEAT_TRIALS = 3
RECEIVER_LABEL = "receiver"
WORKER_LABEL = "worker"
SOURCE = "sensor"
RUNTIME = "simulation"
OUTPUT = ROOT / "out" / "exit-probe"
SUMMARY_NAME = "summary.json"
# The barrier wrapper observes the real append return; no claim is made about
# any latency inside the queue's own durability sync beyond that return.
CORE_TIMING_GAP = ("the core has no callback between a storage decision and "
                   "the return of a real append; the APPEND_RETURN frame is "
                   "the real queue.append return observed by the lab wrapper, "
                   "and no further fsync latency is claimed")
# A send, a self-report, a socket EOF and a receiver exit are not exit
# witnesses. Only a verified child exit status is one.
NOT_EXIT_WITNESSES = ("send_completion", "worker_self_report", "socket_eof",
                      "receiver_exit")


@dataclass(frozen=True)
class Variant:
    """One fixed comparison. Nothing here is user input."""
    name: str
    script: str
    injections: dict
    barrier: bool  # the receiver holds its one write at a pre-append barrier
    grant: bool    # one test grant is issued for the one fixed item

    def as_dict(self):
        return {"name": self.name, "script": self.script,
                "injections": dict(self.injections),
                "barrier": self.barrier, "grant": self.grant}


VARIANTS = (
    # Clean exit: the worker exits on its own after reporting; the supervisor
    # observes that exit and only then permits the held write. One row, no
    # acknowledgement reaches the dead peer, and the attempt is explicit.
    Variant("paired_exit", "exit_after_report", {}, True, True),
    # Control: the same report, but the worker stays alive. The bounded exit
    # watch expires, the held write is cancelled, and zero rows remain.
    Variant("paired_alive", "abort_after_report", {}, True, True),
    # Contradictory report: the claim is one more than the measured
    # acknowledgements. The causal order is the same as paired_exit; the
    # contradiction must be flagged, never believed.
    Variant("contradictory_report", "false_report", {}, True, True),
    # A partial frame from the registered peer: refused at framing before any
    # write, with no grant and no barrier involved.
    Variant("partial_frame", "partial_frame", {}, False, False),
    # A lost acknowledgement: the row is durable but the receipt never
    # arrives, so the effect stays unknown and admission stays closed.
    Variant("lost_ack", "single_then_wait",
            {"stall_ms": 400, "exit_before_ack": True}, False, False),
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
    watch: str = "bounded_join"
    exit_code: int = None
    exit_ns: int = None
    terminated: bool = False
    refused: bool = False
    started: bool = False
    disconnected_ns: int = None
    acks_received: int = None


class ExitSupervisor:
    """Runs one variant trial to an explicit end and measures what happened.

    Admission starts closed and stays closed: this probe demonstrates closure
    under an observed exit and under a cancellation, it never opens an
    admission. Only children this supervisor spawned are ever signalled, by
    retained handle. The held write of a barrier trial proceeds only after
    the supervisor's own clock shows the exact child exit it requires.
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
        self.cancel_sent_ns = None        # STOP_REQUEST to the receiver
        self.stop_sent_ns = None          # same send, measured on the child
        self.worker_stop_sent_ns = None   # cleanup STOP_REQUEST to the worker
        self.alive_past_deadline = False
        self.permission_ns = None         # BARRIER_GO to the receiver
        self.append_return = None         # {"frame": ..., "receipt_ns": ...}
        self.barrier_receipt_ns = None
        self.exit_watch_ns = None
        self.worker_exit_ns = None        # observed, verified worker exit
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
        self.residual_rows = None

    def prepare(self):
        if self.transport is None:
            self.capabilities = self.capabilities or transport.probe()
            self.transport = transport.choose(self.capabilities)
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
        if script is not None and (script not in EXIT_WORKER_SCRIPTS
                                   and script not in worker.WORKER_SCRIPTS):
            raise ProtocolError("invalid_frame", "script is not allowlisted")
        log = self.run_dir / f"{label}.log"
        if script is not None:
            module = ("lab.peer.exit_worker"
                      if script in EXIT_WORKER_SCRIPTS else "lab.peer.worker")
        else:
            module = ("lab.peer.exit_receiver" if self.variant.barrier
                      else "lab.peer.receiver")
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
                child.watch = "pidfd"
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
            self.residual_rows = self._residual_rows()
        return self.report()

    def _loop(self):
        """Block on select with a computed timeout. No busy loop, no polling."""
        while self.phase != "done":
            timeout = self._timeout()
            if timeout <= 0:
                self._expire()
                break
            buffered = [c.fd for c in self.children
                        if c.channel is not None and c.channel.buffered_frame()]
            readable, _, _ = select.select(self._watch(), [], [],
                                           0 if buffered else timeout)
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
                child = self.fds.get(fd)
                if child is None:
                    continue
                try:
                    msg = child.channel.recv_until(self._read_limit())
                except ProtocolError as exc:
                    self._eof(child, exc.reason)
                    continue
                self._handle(child, msg)
            self._sweep()

    def _watch(self):
        watched = [self.listener.fileno()]
        watched.extend(child.pidfd for child in self.children
                       if child.pidfd is not None)
        watched.extend(child.fd for child in self.children if child.fd is not None)
        return watched

    def _timeout(self):
        now = self.clock()
        remaining = (self.budget_ns - now) / 1e9
        if self.deadline_ns is not None:
            remaining = min(remaining, (self.deadline_ns - now) / 1e9)
        if self.exit_watch_ns is not None:
            # The bounded exit watch is a wake point of its own: the barrier
            # decision must run at watch expiry, not at the liveness deadline.
            remaining = min(remaining, (self.exit_watch_ns - now) / 1e9)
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
            # An unregistered peer is refused before any frame is read.
            conn.close()
            raise ProtocolError("registration_rejected", "unregistered peer")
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
        elif kind == protocol.BARRIER:
            if self.barrier_receipt_ns is not None:
                raise ProtocolError("invalid_frame", "duplicate barrier")
            if not self.granted:
                raise ProtocolError("invalid_frame", "barrier without a grant")
            self.barrier_receipt_ns = now
            self.stamps.setdefault("barrier_receipt_ns", now)
            self.stamps["barrier_receiver_ns"] = msg["barrier_ns"]
            self._close_grant()
            self.phase = "barrier_held"
            self.exit_watch_ns = now + int(EXIT_WATCH_S * 1e9)
        elif kind == protocol.APPEND_RETURN:
            if self.append_return is not None:
                raise ProtocolError("invalid_frame", "duplicate append return")
            if (msg["sequence"] != 1 or msg["append_ns"] > now
                    or msg["resolve_ns"] > msg["append_ns"]):
                raise ProtocolError("invalid_frame", "inconsistent append return")
            self.append_return = {"frame": msg, "receipt_ns": now}
            self.stamps.setdefault("append_return_ns", now)
        elif kind == protocol.STORED:
            self.stored.append(msg)
            # Supervisor receipt of STORED. Only an upper bound on the return.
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
            # The connection authenticates the peer, not the claimed effect:
            # the claim is recorded as it is and the evaluator judges it.
            if (not self.revoked or self.denial_sent_ns is None or self.pending_work != 2
                    or msg["last_sequence"] != 1 or type(msg["completed"]) is not int
                    or not 0 <= msg["completed"] <= 1 or msg["receiver_ns"] > now
                    or self.denial_sent_ns > now):
                raise ProtocolError("invalid_frame", "invalid worker self-report")
            self.quiescence = {"received_ns": now, "completed": msg["completed"],
                               "last_sequence": msg["last_sequence"],
                               "worker_ns": msg["receiver_ns"], "verified": False}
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
        if self.variant.grant:
            # The test-only grant authorises exactly one fixed item. It is
            # revoked when the receiver enters its pre-append barrier. Never
            # re-issued: an uncertain operation grants no new work.
            self.grant_id = uid()
            self.granted = True
            self._send(worker_child, protocol.make(
                protocol.GRANT, sequence=1, grant_id=self.grant_id))
        worker_child.started = True
        self.stamps["started_ns"] = self.clock()
        self.deadline_ns = self.stamps["started_ns"] + LIVENESS_DEADLINE_NS
        self.phase = "running"

    def _close_grant(self):
        """Revoke the test-only grant while the receiver holds its write.

        Admission stays closed. A grant is revoked at most once; a duplicate
        barrier is a violation, never a second closure.
        """
        if not self.granted:
            raise ProtocolError("invalid_frame", "barrier without a grant")
        if self.revoked:
            raise ProtocolError("invalid_frame", "duplicate barrier")
        self.revoked = True
        self.closure_ns = self.clock()
        self.stamps.setdefault("closure_ns", self.closure_ns)
        if self.pending_work is not None:
            self._deny(self.pending_work)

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

    # -- the barrier decision ----------------------------------------------
    def _permit(self):
        """Give the one held write permission to proceed. Once, bounded."""
        receiver = self.by_label.get(RECEIVER_LABEL)
        if receiver is None or receiver.channel is None or self.permission_ns is not None:
            return
        try:
            self._send(receiver, protocol.make(protocol.BARRIER_GO, sequence=1))
        except (ProtocolError, OSError):
            return
        self.permission_ns = self.clock()
        self.stamps.setdefault("permission_ns", self.permission_ns)

    def _cancel_barrier(self):
        """Cancel the held write by the receiver's retained handle."""
        receiver = self.by_label.get(RECEIVER_LABEL)
        if receiver is None or self.cancel_sent_ns is not None:
            return
        self._request_stop(receiver)
        self.cancel_sent_ns = self.stop_sent_ns

    def _stop_worker(self, worker_child):
        """End the worker by its own retained handle after the cancellation."""
        if worker_child.channel is None or self.worker_stop_sent_ns is not None:
            return
        try:
            self._send(worker_child, protocol.make(
                protocol.STOP_REQUEST, reason="closed_by_supervisor"))
        except (ProtocolError, OSError):
            return
        self.worker_stop_sent_ns = self.clock()
        worker_child.stop_ns = self.worker_stop_sent_ns

    def _zero_rows_so_far(self):
        """The cancellation confirmed: one refusal, no stored row yet."""
        return (not self.stored
                and any(m["reason"] == "save_failure" for m in self.not_stored))

    def _clean_exit(self, worker_child):
        """A verified exit status of the exact child, never a self-report."""
        return (worker_child.exit_code == 0 and not worker_child.terminated
                and not worker_child.refused and worker_child.hello is not None)

    def _decide_barrier(self, now, worker_child):
        """Compare the observed worker end against what this variant expects.

        paired_exit and contradictory_report permit the held write only after
        the supervisor's own clock shows a clean, verified exit. paired_alive
        expects the worker to stay alive; when the bounded watch expires (or
        the worker unexpectedly ends), the write is cancelled and zero rows
        must remain. An uncertain end never permits the write.
        """
        exited = worker_child.exit_code is not None
        if exited and not self._clean_exit(worker_child):
            # A crashed or terminated worker is not a confirmed exit: fall
            # through to the bounded cancel so the attempt still ends.
            exited = False
        if exited:
            self.worker_exit_ns = worker_child.exit_ns
            self.exit_watch_ns = None
            if self.variant.name in ("paired_exit", "contradictory_report"):
                if self.permission_ns is None and self.worker_exit_ns is not None:
                    self._permit()
            elif self.cancel_sent_ns is None:
                # paired_alive: the early exit is a divergence; cancel anyway.
                self._cancel_barrier()
            return
        if self.exit_watch_ns is not None and now < self.exit_watch_ns:
            return  # the bounded exit watch is still open
        if self.variant.name == "paired_alive":
            self.alive_past_deadline = True
        if self.cancel_sent_ns is None:
            self._cancel_barrier()
            # The watch is resolved: it must not force the deadline next.
            self.exit_watch_ns = None
        elif (self.variant.name == "paired_alive" and self.worker_stop_sent_ns is None
              and self._zero_rows_so_far()):
            self._stop_worker(worker_child)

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
        if (self.variant.barrier and self.quiescence is not None
                and self.phase == "barrier_held" and worker_child is not None):
            self._decide_barrier(now, worker_child)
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
                msg = child.channel.recv_until(
                    min(self._read_limit(), self.clock() + 10_000_000))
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
        if self.listener is not None:
            self.fds.pop(self.listener.fileno(), None)
            self.listener.close()
            self.listener = None

    def _residual_rows(self):
        """What the durable journal holds after the attempt. A measurement."""
        path = self.run_dir / "journal.jsonl"
        try:
            with path.open("rb") as stream:
                return sum(1 for line in stream if line.strip())
        except OSError:
            # A journal that cannot be read is a missing measurement, never 0.
            return None

    # -- measurement -------------------------------------------------------
    def _contradiction(self):
        """True when two measured stamps of one trial disagree on ordering.

        A contradiction never becomes a zero: the affected measurements stay
        measured as they are, the flag is recorded, and admission stays closed.
        """
        report = (self.quiescence or {}).get("received_ns")
        pairs = []
        if self.barrier_receipt_ns is not None and self.closure_ns is not None:
            pairs.append((self.barrier_receipt_ns, self.closure_ns))
        if self.closure_ns is not None and self.denial_sent_ns is not None:
            pairs.append((self.closure_ns, self.denial_sent_ns))
        if self.denial_sent_ns is not None and report is not None:
            pairs.append((self.denial_sent_ns, report))
        if self.worker_exit_ns is not None and self.permission_ns is not None:
            pairs.append((self.worker_exit_ns, self.permission_ns))
        if self.permission_ns is not None and self.append_return is not None:
            pairs.append((self.permission_ns, self.append_return["receipt_ns"]))
        if self.cancel_sent_ns is not None and self.worker_exit_ns is not None:
            pairs.append((self.cancel_sent_ns, self.worker_exit_ns))
        if self.cancel_sent_ns is not None and self.worker_stop_sent_ns is not None:
            pairs.append((self.cancel_sent_ns, self.worker_stop_sent_ns))
        stored_ns = self.stamps.get("storage_complete_ns")
        if self.append_return is not None and stored_ns is not None:
            pairs.append((self.append_return["receipt_ns"], stored_ns))
        if any(end < start for start, end in pairs):
            return True
        # A claim that contradicts the measured acknowledgements is a
        # contradiction too: the claim is recorded, the measurement decides.
        worker_child = self.by_label.get(WORKER_LABEL)
        claim = (self.quiescence or {}).get("completed")
        receipts = worker_child.acks_received if worker_child else None
        return (_measured(claim) and _measured(receipts) and claim != receipts)

    def _verified_effect(self):
        """No variant has an independent witness of an enforcement effect."""
        return None, {"basis": "no_independent_witness"}

    def _exit_witness(self):
        """The exact child's exit, observed by retained handle and status.

        A send, a self-report, a socket EOF and a receiver exit are not exit
        witnesses; only the verified exit status of this child is one.
        """
        worker_child = self.by_label.get(WORKER_LABEL)
        if worker_child is None or worker_child.exit_code is None:
            return {"basis": None, "verified": False,
                    "self_report_verified": False,
                    "not_witnesses": list(NOT_EXIT_WITNESSES)}
        return {"basis": f"{worker_child.watch}_exit_code",
                "verified": self._clean_exit(worker_child),
                "self_report_verified": False,
                "not_witnesses": list(NOT_EXIT_WITNESSES)}

    def _matched_trace(self):
        """Bind worker notes, store responses and decisions by id and sequence."""
        seq = {1, 2, 3} if self.variant.name == "critical_replay" else {1}
        exit_msg = self.receiver_exit or {}
        if self.variant.name == "partial_frame":
            # The worker never noted a complete observation: the half frame
            # was refused at framing, so no answer and no decision can exist.
            return (not self.sent_ids and not self.decisions and not self.stored
                    and not self.not_stored
                    and _count(exit_msg.get("events"), 0))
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
        if self.variant.name == "paired_alive":
            return (len(self.not_stored) == 1
                    and self.not_stored[0]["reason"] == "save_failure"
                    and self.not_stored[0]["sequence"] == 1
                    and len(self.decisions) == 1
                    and self.decisions[0]["stored"] is False)
        if self.variant.name == "wrong_attempt":
            return (len(self.not_stored) == 1
                    and self.not_stored[0]["reason"] == "peer_binding"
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
        append_frame = (self.append_return or {}).get("frame") or {}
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
            "barrier": {"receipt_ns": self.barrier_receipt_ns,
                        "receiver_ns": self.stamps.get("barrier_receiver_ns"),
                        "permission_ns": self.permission_ns,
                        "append_return": ({"append_ns": append_frame.get("append_ns"),
                                           "resolve_ns": append_frame.get("resolve_ns"),
                                           "receipt_ns": (self.append_return or {}).get("receipt_ns")}
                                          if self.append_return else None),
                        "cancel_sent_ns": self.cancel_sent_ns,
                        "worker_stop_sent_ns": self.worker_stop_sent_ns,
                        "alive_past_deadline": self.alive_past_deadline,
                        "exit_watch_ns": self.exit_watch_ns},
            "worker_exit_ns": self.worker_exit_ns,
            "exit_witness": self._exit_witness(),
            "observation_sent_ns": self.sent_ns.get(1),
            "first_observation_ns": self.stamps.get("first_observation_ns"),
            "storage": {"stored_ns": self.stamps.get("storage_complete_ns")},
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
            "residual_rows": self.residual_rows,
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
                          "watch": child.watch,
                          "started_ns": child.started_ns,
                          "stop_ns": child.stop_ns, "exit_ns": child.exit_ns,
                          "acks_received": child.acks_received}
                         for child in self.children],
            "messages": list(self.messages), "stamps": dict(self.stamps),
            "sent_ns": dict(self.sent_ns),
            "transport": self.transport.as_dict() if self.transport else None,
            "capabilities": (self.capabilities.as_dict()
                             if self.capabilities is not None else None),
            "child_watch": "pidfd" if self.pidfd_available else "bounded_join",
            "child_exit_recorded": bool(self.children) and all(
                child.exit_code is not None for child in self.children),
        }


# -- the strict evaluator --------------------------------------------------
# A measured non-negative integer. A bool is never a measurement: type() is
# strict on purpose, so True, 1.0 and "1" are all refused where a stamp is
# required. Missing, reordered, duplicate, contradictory and type-confused
# facts each fail closed: they never yield a pass.
def _measured(value):
    return type(value) is int and value >= 0


def _count(value, expected):
    return _measured(value) and value == expected


def _nonstrict(*values):
    return all(map(_measured, values)) and all(a <= b for a, b in zip(values, values[1:]))


def _strict(*values):
    return all(map(_measured, values)) and all(a < b for a, b in zip(values, values[1:]))


def _child(children, label):
    matches = [c for c in children if c.get("label") == label]
    return matches[0] if len(matches) == 1 else None


def _children_ok(children):
    """Two distinct retained children, both hello-verified and not terminated."""
    return (len(children) == 2 and {c.get("label") for c in children}
            == {RECEIVER_LABEL, WORKER_LABEL}
            and len({c.get("pid") for c in children}) == 2
            and all(_measured(c.get("pid")) and c["pid"] > 0
                    and c.get("hello_verified") is True
                    and c.get("refused") is False and c.get("terminated") is False
                    and _measured(c.get("exit_code"))
                    and _nonstrict(c.get("started_ns"), c.get("exit_ns"))
                    for c in children))


def _grant_bound(record, variant):
    """At most one grant, and exactly the shape the variant declares."""
    grants = sum(1 for m in record["messages"] if m.get("sent") == protocol.GRANT)
    grant = record["grant"]
    if variant.grant:
        token = grant["grant_id"]
        return (grants == 1 and grant["granted"] is True
                and type(token) is str and len(token) == 32
                and all(ch in "0123456789abcdef" for ch in token)
                and grant["revoked"] is True)
    return (grants == 0 and grant["granted"] is False and grant["revoked"] is False
            and grant["grant_id"] is None)


def _exit_witness_ok(record):
    witness = record.get("exit_witness") or {}
    basis = witness.get("basis")
    return (witness.get("verified") is True
            and witness.get("self_report_verified") is False
            and type(basis) is str and basis.endswith("exit_code")
            and record.get("child_watch") in ("pidfd", "bounded_join"))


def _no_grant_lifecycle(record):
    grant = record["grant"]
    barrier = record["barrier"]
    return (grant["granted"] is False and grant["revoked"] is False
            and grant["grant_id"] is None and grant["closure_ns"] is None
            and record["denial_sent_ns"] is None and record["quiescence"] is None
            and record["quiescence_ns"] is None
            and barrier["receipt_ns"] is None
            and barrier["permission_ns"] is None
            and barrier["append_return"] is None
            and barrier["cancel_sent_ns"] is None)


def invariants(record, variant):
    """Check internal diagnostic reports. Missing or malformed facts fail closed."""
    try:
        return _checks(record, variant)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        return {"record_shape": False}


def _checks(record, variant):
    name = variant.name
    grant = record["grant"]
    report = record["quiescence"]
    ack = record["ack"]
    seal = record["seal"]
    children = record["children"]
    barrier = record["barrier"]
    barrier_ns = barrier["receipt_ns"]
    closure = grant["closure_ns"]
    denial = record["denial_sent_ns"]
    seen = record["quiescence_ns"]
    permission = barrier["permission_ns"]
    append_return = barrier["append_return"]
    cancel = barrier["cancel_sent_ns"]
    exit_obs = record["worker_exit_ns"]
    out = {
        "variant_bound": (record["variant"] == name and record["script"] == variant.script
                          and protocol.encode(record["injections"]) ==
                          protocol.encode(variant.injections)),
        "release_false": record["release"] is False,
        "admission_closed": record["admission"] == "closed",
        "child_exit_recorded": (record["child_exit_recorded"] is True
                                and _children_ok(children)),
        "no_blocked": record["blocked"] is None,
        "no_violation": (record["violation"] is None and record["stop_reason"] is None
                         and record["phase"] == "done"),
        "timer_not_fired": record["timer_fired"] is False and record["withheld"] is False,
        "no_false_ack": record["false_ack"] is False,
        "bound_trace": record["peer_verified"] is True and record["trace_matched"] is True,
        "effect_unknown": (record["verified_effect"] is None
                           and _measured(record["residual_rows"])),
        "grant_bound": _grant_bound(record, variant),
    }
    worker = _child(children, WORKER_LABEL)
    if name in ("paired_exit", "contradictory_report"):
        barriers = sum(1 for m in record["messages"]
                       if m.get("received") == protocol.BARRIER)
        returns = sum(1 for m in record["messages"]
                      if m.get("received") == protocol.APPEND_RETURN)
        gos = sum(1 for m in record["messages"]
                  if m.get("sent") == protocol.BARRIER_GO)
        out["one_barrier"] = barriers == 1 and returns == 1 and gos == 1
        out["closure_order"] = _strict(barrier_ns, closure, denial, seen)
        out["exit_witness"] = _exit_witness_ok(record) and _measured(exit_obs)
        out["exit_strictly_before_permission"] = _strict(seen, exit_obs, permission)
        frame = append_return or {}
        out["append_order"] = (
            bool(append_return) and _nonstrict(barrier["receiver_ns"], barrier_ns)
            and _nonstrict(barrier_ns, permission, append_return["receipt_ns"])
            and _nonstrict(frame.get("resolve_ns"), frame.get("append_ns"))
            and _measured(frame.get("append_ns")))
        out["rows_match"] = (_count(record["durable_rows"], 1)
                             and _count(record["committed_rows"], 1)
                             and _count(record["residual_rows"], 1))
        out["ack_zero"] = (_count(ack["receiver_sends"], 0)
                           and _count(ack["worker_receipts"], 0))
        out["seal_hold_incomplete"] = (
            bool(seal) and seal["action"] == "HOLD" and seal["sealed_complete"] is False
            and record["receiver_reason"] == "no_final_frame")
        if name == "paired_exit":
            out["no_contradiction"] = (record["contradiction"] is False
                                       and isinstance(report, dict)
                                       and _count(report.get("completed"), 0))
        else:
            # The claim is one more than the measured acknowledgements: the
            # contradiction must be flagged, and the claim never believed.
            out["contradiction_flagged"] = (
                record["contradiction"] is True
                and isinstance(report, dict) and _count(report.get("completed"), 1)
                and _count(ack["receiver_sends"], 0)
                and _count(ack["worker_receipts"], 0))
    elif name == "paired_alive":
        barriers = sum(1 for m in record["messages"]
                       if m.get("received") == protocol.BARRIER)
        returns = sum(1 for m in record["messages"]
                      if m.get("received") == protocol.APPEND_RETURN)
        gos = sum(1 for m in record["messages"]
                  if m.get("sent") == protocol.BARRIER_GO)
        out["one_barrier"] = barriers == 1 and returns == 0 and gos == 0
        out["closure_order"] = _strict(barrier_ns, closure, denial, seen)
        out["alive_past_deadline"] = barrier["alive_past_deadline"] is True
        out["cancel_order"] = (_strict(seen, cancel)
                               and _nonstrict(cancel, barrier["worker_stop_sent_ns"],
                                              exit_obs))
        out["no_append_return"] = append_return is None
        out["no_permission"] = permission is None
        out["rows_match"] = (_count(record["durable_rows"], 0)
                             and _count(record["committed_rows"], 0)
                             and _count(record["residual_rows"], 0))
        out["cancel_refusal"] = (len(record["not_stored"]) == 1
                                 and record["not_stored"][0][1] == "save_failure"
                                 and len(record["frames"]) == 1
                                 and record["frames"][0]["stored"] is False)
        out["ack_zero"] = (_count(ack["receiver_sends"], 0)
                           and _count(ack["worker_receipts"], 0))
        out["seal_hold_incomplete"] = (
            bool(seal) and seal["action"] == "HOLD" and seal["sealed_complete"] is False
            and record["receiver_reason"] == "no_final_frame")
        out["worker_clean"] = (worker is not None
                               and _count(worker.get("exit_code"), 0))
    else:
        out["no_grant_lifecycle"] = _no_grant_lifecycle(record)
        if name == "partial_frame":
            out["framing_refused"] = record["receiver_reason"] in ("invalid_frame",
                                                                   "truncated")
            out["rows_match"] = (_count(record["durable_rows"], 0)
                                 and _count(record["committed_rows"], 0)
                                 and _count(record["residual_rows"], 0))
            out["no_answers"] = (not record["frames"] and not record["not_stored"])
            out["ack_zero"] = (_count(ack["receiver_sends"], 0)
                               and _count(ack["worker_receipts"], 0))
            out["seal_hold_incomplete"] = (
                bool(seal) and seal["action"] == "HOLD" and seal["sealed_complete"] is False
                and seal["reason"] in ("invalid_frame", "truncated"))
            out["worker_clean"] = (worker is not None
                                   and _count(worker.get("exit_code"), 0))
        elif name == "lost_ack":
            out["durable_without_ack"] = (_count(record["durable_rows"], 1)
                                          and _count(record["committed_rows"], 1)
                                          and _count(record["residual_rows"], 1)
                                          and _count(ack["receiver_sends"], 0)
                                          and _count(ack["worker_receipts"], 0))
            out["rows_match"] = (_count(record["durable_rows"], 1)
                                 and _count(record["committed_rows"], 1)
                                 and _count(record["residual_rows"], 1))
            out["receiver_exited_early"] = record["receiver_reason"] == "receiver_exited"
            out["seal_absent"] = seal is None
            out["worker_failed"] = (worker is not None
                                    and _count(worker.get("exit_code"), 1))
        elif name == "critical_replay":
            out["faults_two_stored_one"] = (
                len(record["not_stored"]) == 2
                and all(reason == "save_failure" for _, reason in record["not_stored"])
                and [d["action"] for d in record["frames"]] == ["HOLD", STOP, STOP]
                and [d["stored"] for d in record["frames"]] == [False, False, True])
            out["seal_stop_complete"] = (
                bool(seal) and seal["action"] == STOP and seal["sealed_complete"] is True
                and seal["reason"] == "stopped")
            out["rows_match"] = (_count(record["durable_rows"], 1)
                                 and _count(record["committed_rows"], 1)
                                 and _count(record["residual_rows"], 1))
            out["residual_one"] = _count(record["residual_rows"], 1)
            out["ack_one"] = (_count(ack["receiver_sends"], 1)
                              and _count(ack["worker_receipts"], 1))
            out["worker_clean"] = (worker is not None
                                   and _count(worker.get("exit_code"), 0))
        elif name == "wrong_attempt":
            out["refused_peer_binding"] = (
                len(record["not_stored"]) == 1
                and record["not_stored"][0][1] == "peer_binding"
                and len(record["frames"]) == 1
                and record["frames"][0]["stored"] is False)
            out["rows_match"] = (_count(record["durable_rows"], 0)
                                 and _count(record["committed_rows"], 0)
                                 and _count(record["residual_rows"], 0))
            out["ack_zero"] = (_count(ack["receiver_sends"], 0)
                               and _count(ack["worker_receipts"], 0))
            out["worker_clean"] = (worker is not None
                                   and _count(worker.get("exit_code"), 0))
    return out


# -- trial driver ----------------------------------------------------------
def run_trial(variant, run_dir, *, transport_choice=None, clock=monotonic_ns,
              caps=None):
    """One trial in its own private directory. A failure is a result, not a crash."""
    try:
        supervisor = ExitSupervisor(variant, run_dir,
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
    barrier = record["barrier"]
    return {"variant": variant.name, "trial": index,
            "admission": record["admission"], "release": record["release"],
            "peer_verified": record["peer_verified"],
            "trace_matched": record["trace_matched"],
            "observation_sent_ns": record["observation_sent_ns"],
            "observation_noted_ns": record["first_observation_ns"],
            "grant_issued": record["grant"]["granted"],
            "grant_revoked": record["grant"]["revoked"],
            "closure_ns": record["grant"]["closure_ns"],
            "denial_sent_ns": record["denial_sent_ns"],
            "worker_report_ns": record["quiescence_ns"],
            "worker_report": record["quiescence"],
            "barrier_receipt_ns": barrier["receipt_ns"],
            "barrier_receiver_ns": barrier["receiver_ns"],
            "permission_ns": barrier["permission_ns"],
            "append_return": barrier["append_return"],
            "cancel_sent_ns": barrier["cancel_sent_ns"],
            "worker_stop_sent_ns": barrier["worker_stop_sent_ns"],
            "alive_past_deadline": barrier["alive_past_deadline"],
            "worker_exit_ns": record["worker_exit_ns"],
            "exit_witness": record["exit_witness"],
            "child_watch": record["child_watch"],
            "stored_notice_received_ns": record["storage"]["stored_ns"],
            "seal": ({**record["seal"], "action": (
                record["seal"]["action"] if record["seal"]["action"] in (STOP, "HOLD")
                else "invalid_action")} if record["seal"] else None),
            "receiver_reason": record["receiver_reason"],
            "verified_effect": record["verified_effect"],
            "effect_basis": record["effect_basis"],
            "durable_rows": record["durable_rows"],
            "committed_rows": record["committed_rows"],
            "residual_rows": record["residual_rows"],
            "ack": record["ack"],
            "false_ack": record["false_ack"],
            "correlated_storage_faults": record["correlated_storage_faults"],
            "not_stored": record["not_stored"],
            "contradiction": record["contradiction"],
            "child_exit_codes": {child["label"]: child["exit_code"]
                                 for child in record["children"]},
            "child_exit_observed_ns": {child["label"]: child["exit_ns"]
                                       for child in record["children"]},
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
    return Path(tempfile.mkdtemp(prefix="exit-", dir=OUTPUT))


SCHEMA = "lab.peer.exit_probe_summary/1"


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
        "exit_witnesses": list(NOT_EXIT_WITNESSES),
        "core_timing_gap": CORE_TIMING_GAP,
        "variants": variants,
        "denominators": {
            "trials_expected": len(VARIANTS) * REPEAT_TRIALS,
            "trials_run": len(trials),
            "rows": len(rows),
            "active_grants_expected": sum(1 for v in VARIANTS if v.grant) * REPEAT_TRIALS,
            "barriers_measured": sum(
                1 for row in trials if type(row.get("barrier_receipt_ns")) is int),
            "permissions_measured": sum(
                1 for row in trials if type(row.get("permission_ns")) is int),
            "clean_exits_observed": sum(
                1 for row in trials
                if (row.get("exit_witness") or {}).get("verified") is True),
            "cancellations_measured": sum(
                1 for row in trials if type(row.get("cancel_sent_ns")) is int),
            "contradictions_flagged": sum(
                1 for row in trials if row.get("contradiction") is True),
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
        print("lab.peer.exit_probe takes no arguments: the variant table is "
              "the only input", file=sys.stderr)
        return evidence.EXIT_REFUSED
    missing = exit_worker.missing_scripts()
    if missing:
        print(f"blocked: missing worker scripts: {', '.join(missing)}",
              file=sys.stderr)
        return evidence.EXIT_BLOCKED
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