"""Independent supervisor: closed by default, one monotonic deadline, own children.

The supervisor is a separate process from the receiver and the producer, and it
is the only party that decides admission. It starts closed and stays closed
unless a clean, reconciled run proves otherwise, so neither storage nor a
blocked receiver can open it by being quiet.

Rules this module keeps:

* it watches the receiver with a monotonic deadline and withholds new work when
  the deadline passes, instead of waiting forever or polling in a busy loop;
* it blocks on ``select`` over its own descriptors with a computed timeout;
* it signals only the children it spawned itself, by retained process handle;
* every case, script and injection is resolved by name from the fixed allowlist,
  never from a command line, an environment variable or a payload;
* a missing measurement is reported as missing, never as zero.
"""
import json
import os
import select
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic_ns

from controller.policy import ROOT, digest
from observe.decision import HOLD, STOP
from observe.events import Binding, uid

from lab.peer import identity, liveness, protocol, scenarios, transport
from lab.peer.protocol import ProtocolError
from lab.peer.transport import BlockedCapability, Channel, private_directory

# Bounds. The startup budget covers interpreter start and imports; the
# liveness deadline is the receiver watch; the case budget bounds everything.
STARTUP_BUDGET_S = 10.0
LIVENESS_DEADLINE_NS = 3 * 10**9
CASE_BUDGET_NS = 60 * 10**9
CHILD_WAIT_S = 5.0
# Fallback when this kernel offers no process file descriptor: a child that
# closed its channel is joined by its retained handle within this bound, so
# the loop can never sleep past its own deadline.
CHILD_JOIN_S = 2.0
MAX_CHILDREN = 4
# Bounds of the owner stage of the liveness cases. An owner is a short-lived
# child that does a few durable writes, so this bound is generous; a bound that
# passes without an exit is reported, never answered with a guessed code.
OWNER_WAIT_S = 5.0
OWNER_RESULT_MAX_BYTES = 64 * 1024
# The liveness expectations only the persistent owner stage can measure. Each
# one is compared against the allowlisted expectation, and a key that no owner
# reported stays None instead of silently becoming a zero.
OWNER_KEYS = ("reconciled", "affected_run_held", "fresh_control_admitted",
              "second_owner_refused", "one_owner", "residual_preserved",
              "admission_after_death", "fresh_run_id_required",
              "second_restart_residual")
# This lab runs no container runtime, so it claims none. Both values are
# vocabulary the core already defines (observe.events.SCHEMA, mirrored by
# identity.SOURCES / identity.RUNTIMES); they are checked against it below
# rather than invented here.
RUNTIME = "simulation"
SOURCE = "sensor"
RECEIVER_LABEL = "receiver"


class SupervisorError(Exception):
    """The experiment could not be run as allowlisted. The reason is a code."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


@dataclass
class Child:
    """One retained handle. The only thing this supervisor is allowed to signal."""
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
    started: bool = False
    exit_code: int = None
    exit_ns: int = None
    terminated: bool = False
    refused: bool = False
    disconnected_ns: int = None
    acks_received: int = None


@dataclass
class OwnerRun:
    """One retained handle to one owner process and what that owner measured."""
    index: int
    verb: str
    process: subprocess.Popen
    log: Path
    started_ns: int
    pidfd: int = None
    release: object = None
    ready: bool = False
    terminated: bool = False
    exit_code: int = None
    exit_ns: int = None
    error: str = None
    facts: dict = None


class Supervisor:
    """Runs one allowlisted case to an explicit end and measures what happened."""

    def __init__(self, case, run_dir, *, transport_choice=None, clock=monotonic_ns):
        if type(case) is not scenarios.Scenario or scenarios.BY_NAME.get(case.name) is not case:
            raise SupervisorError("invalid_frame", "case is not allowlisted")
        self.case = case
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
        self.supervisor_action = None
        self.supervisor_stopped = False
        self.withheld = False
        self.violation = None
        self.stop_reason = None
        self.blocked = None
        self.phase = "prepared"
        self.receiver_exit = None
        self.peer_verified = None
        self.result = None
        self.stored = []
        self.not_stored = []
        self.decisions = []
        self.sent_ns = {}
        self.budget_ns = self.clock() + CASE_BUDGET_NS
        self.deadline_ns = None
        self.owners = []
        self.owner = None
        self.owner_error = None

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
            # A drift in the core vocabulary is a refusal, never a new one.
            raise SupervisorError("registration_rejected",
                                  "source or runtime outside the core vocabulary")
        name = self.case.name
        run_id = uid()
        attempt = 1
        binding = Binding(run_id, attempt,
                          digest(f"task:{name}".encode("utf-8")),
                          digest(f"source:{name}".encode("utf-8")),
                          digest(f"workload:{name}".encode("utf-8")),
                          RUNTIME,
                          digest(f"container:{name}:{run_id}".encode("utf-8")))
        return {"run_id": run_id, "attempt": attempt, "source": SOURCE,
                "source_epoch": uid(), "binding": asdict(binding),
                "injections": dict(self.case.injections)}

    def _spawn(self, label, script):
        if len(self.children) >= MAX_CHILDREN:
            raise SupervisorError("invalid_frame", "too many children")
        if script not in scenarios.SCRIPTS and script is not None:
            raise SupervisorError("invalid_frame", "script is not allowlisted")
        log = self.run_dir / f"{label}.log"
        module = "lab.peer.producer" if script else "lab.peer.receiver"
        command = ([sys.executable, "-B", "-m", module, str(self.run_dir)]
                   + ([script] if script else []))
        with log.open("wb") as stream:
            process = subprocess.Popen(command, cwd=str(ROOT),
                                       stdin=subprocess.DEVNULL, stdout=stream,
                                       stderr=stream, close_fds=True)
        child = Child(label=label, script=script or "", process=process, log=log,
                      started_ns=self.clock())
        if hasattr(os, "pidfd_open"):
            # The kernel's own exit signal for this retained child, so the
            # watch loop wakes on the event instead of polling or sleeping.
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
            raise SupervisorError("registration_rejected", f"{child.label} has no channel")
        child.channel.send(msg)
        self.messages.append({"label": child.label, "sent": msg["kind"],
                              "reason": msg.get("reason"),
                              "supervisor_ns": self.clock()})

    # -- children ----------------------------------------------------------
    def _reap(self, child):
        """Record the exit of a child this supervisor spawned. Never guesses."""
        code = child.process.poll()
        if code is None:
            return False
        if child.exit_code is None:
            child.exit_code = code
            child.exit_ns = self.clock()
            self._close_pidfd(child)
        return True

    # -- the attempt -------------------------------------------------------
    def run(self):
        """Run one case to an explicit end. Never raises into the caller."""
        try:
            self.prepare()
            # Every child is spawned before anything is admitted, so the
            # registration can name the producer credentials it expects. The
            # producers stay held until the receiver confirms the registration.
            self._spawn(RECEIVER_LABEL, None)
            self._spawn_producers()
            self._loop()
        except BlockedCapability as exc:
            self.blocked = exc.as_dict()
            self.stop_reason = "blocked_capability"
        except SupervisorError as exc:
            self.stop_reason = exc.reason
            self.violation = self.violation or exc.reason
        except ProtocolError as exc:
            self.violation = self.violation or exc.reason
            self.stop_reason = exc.reason
        except OSError:
            self.violation = self.violation or "child_error"
            self.stop_reason = "child_error"
        finally:
            self._shutdown()
            if self.case.stage == "liveness" and self.blocked is None:
                # The owner stage runs only after the peer attempt is over, so
                # the two measurements stay independent and neither inherits an
                # assumption from the other.
                self._owner_stage()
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
                    # The kernel reported the exit of a retained child.
                    self._close_pidfd(child)
                    self._reap(child)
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
            self._sweep()

    def _watch(self):
        watched = [self.listener.fileno()]
        watched.extend(child.pidfd for child in self.children
                       if child.pidfd is not None)
        watched.extend(child.fd for child in self.children if child.fd is not None)
        return watched

    def _close_pidfd(self, child):
        if child.pidfd is not None:
            self.pidfds.pop(child.pidfd, None)
            try:
                os.close(child.pidfd)
            except OSError:
                pass
            child.pidfd = None

    def _timeout(self):
        now = self.clock()
        remaining = (self.budget_ns - now) / 1e9
        if self.deadline_ns is not None:
            remaining = min(remaining, (self.deadline_ns - now) / 1e9)
        return remaining if remaining > 0 else 0.0

    def _accept(self):
        """Take one child connection and bind it to the retained handle by PID."""
        conn, _ = self.listener.accept()
        channel = Channel(conn, self.transport, timeout=STARTUP_BUDGET_S)
        try:
            msg = channel.recv()
        except (ProtocolError, OSError) as exc:
            channel.close()
            raise SupervisorError(getattr(exc, "reason", "child_error"),
                                  "a new peer sent no hello") from exc
        if msg["kind"] != protocol.HELLO:
            channel.close()
            raise SupervisorError("invalid_frame", f"unexpected {msg['kind']}")
        child = self._by_pid(msg["pid"])
        try:
            actual = channel.peer_credentials()
        except (OSError, identity.IdentityError) as exc:
            channel.close()
            raise SupervisorError("registration_rejected", "no credentials") from exc
        expected = identity.PeerCredentials(msg["pid"], os.getuid(), os.getgid())
        if (child is None or child.hello is not None or child.fd is not None
                or actual != expected or child.process.poll() is not None
                or msg["transport"] != self.transport.kind
                or msg["role"] != ("receiver" if child.label == RECEIVER_LABEL else "producer")):
            channel.close()
            raise SupervisorError("registration_rejected", "unbound control peer")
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
            # measurement, so it is recorded as such and never as zero.
            self.stop_reason = self.stop_reason or "receiver_exited"
        if child.pidfd is None and child.process.poll() is None:
            # No process descriptor on this kernel: join by retained handle
            # within a bound instead of sleeping past the deadline.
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

    def _handle(self, child, msg):
        now = self.clock()
        # The sequence is recorded so the evidence module can correlate one
        # observation with the decision the receiver made for it. A frame that
        # carries no sequence stays without one; nothing is numbered by order.
        self.messages.append({"label": child.label, "received": msg["kind"],
                              "reason": msg.get("reason"),
                              "sequence": msg.get("sequence"),
                              "supervisor_ns": now})
        if child.label == RECEIVER_LABEL:
            self._handle_receiver(child, msg, now)
        else:
            self._handle_producer(child, msg, now)

    def _handle_receiver(self, child, msg, now):
        # Every receiver message refreshes the liveness deadline.
        self.deadline_ns = now + LIVENESS_DEADLINE_NS
        kind = msg["kind"]
        if kind == protocol.READY:
            if (self.phase != "prepared" or msg.get("transport") != self.transport.kind
                    or msg.get("socket") != str(self.run_dir / "peer.sock")):
                raise SupervisorError("registration_rejected", "unexpected receiver")
            self.stamps["ready_ns"] = now
            self._send(child, protocol.make(
                protocol.REGISTER, run_id=self.registration["run_id"],
                attempt=self.registration["attempt"], source=self.registration["source"],
                source_epoch=self.registration["source_epoch"],
                binding=self.registration["binding"],
                expected=dict(self._expected_credentials()),
                injections=self.registration["injections"]))
            self.phase = "registered"
        elif kind == protocol.REGISTERED:
            if (self.phase != "registered" or msg.get("epoch_matches") is not True
                    or any(msg.get(key) != self.registration[key]
                           for key in ("run_id", "attempt", "source", "source_epoch"))):
                raise SupervisorError("registration_rejected", "incorrect registration")
            self.stamps["registered_ns"] = now
            self.phase = "producers"
            # Only now is new work released, and only to the children this
            # supervisor spawned and already holds.
            self._maybe_start()
        elif kind == protocol.PEER_VERIFIED:
            if self.peer_verified is not None:
                raise SupervisorError("registration_rejected", "duplicate peer")
            self.peer_verified = msg
            expected = self._expected_credentials()
            if (not msg["matches"] or msg["expected_pid"] != expected["pid"]
                    or any(msg[k] != expected[k] for k in ("pid", "uid", "gid"))):
                self.violation = "peer_identity_mismatch"
        elif kind == protocol.NOTE and msg["reason"] == "stall_entered":
            self.stamps.setdefault("stall_entered_ns", now)
            self._withhold_during_stall(child, now)
        elif kind == protocol.STORED:
            self.stored.append(msg)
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

    def _handle_producer(self, child, msg, now):
        if msg["kind"] == protocol.NOTE and msg["reason"] == "observation_sent":
            # Both timestamps are optional on the wire; a missing one stays
            # missing in the report instead of becoming a guessed zero.
            if "sequence" in msg and "sent_ns" in msg:
                # The first send of a sequence, not the last: a retry resends
                # the same sequence, and the receiver's first decision for it
                # follows the first send. Keeping the last would postdate that
                # decision and turn the interval into a negative number.
                self.sent_ns.setdefault(msg["sequence"], msg["sent_ns"])
            self.stamps.setdefault("first_observation_ns", now)
        elif msg["kind"] == protocol.STOPPED:
            child.stopped = msg["reason"]
            child.acks_received = msg.get("acks")

    def _expected_credentials(self):
        """The credentials of the one registered producer, from its handle."""
        child = self.registered_child()
        return {"pid": child.process.pid, "uid": os.getuid(), "gid": os.getgid()}

    def registered_child(self):
        """The retained handle of the producer this experiment registers."""
        for child in self.children:
            if child.script and child.script != "impostor":
                return child
        raise SupervisorError("registration_rejected", "no registered producer")

    def _spawn_producers(self):
        for index, (label, script) in enumerate(self.case.producers):
            self._spawn(f"{label}{index}", script)

    def _maybe_start(self):
        """Release the producers only after the registration reached the receiver."""
        if self.phase != "producers":
            return
        held = [child for child in self.children if child.script]
        connected = [child for child in held if child.fd is not None]
        if len(connected) < len(held):
            return  # wait for every producer to present itself; no partial start
        pending = [child for child in held if not child.started]
        if not pending:
            return
        fields = {"scenario": self.case.name,
                  "run_id": self.registration["run_id"],
                  "attempt": self.registration["attempt"],
                  "source": self.registration["source"],
                  "source_epoch": self.registration["source_epoch"],
                  "binding": self.registration["binding"]}
        for child in pending:
            if child.script == "impostor":
                # The impostor is told the identity it must declare, so the
                # report can show that declared fields prove nothing against
                # the kernel credentials of the connecting process.
                self._send(child, protocol.make(
                    protocol.START,
                    declared_pid=self._expected_credentials()["pid"], **fields))
            else:
                self._send(child, protocol.make(protocol.START, **fields))
            child.started = True
        self.stamps["started_ns"] = self.clock()
        self.deadline_ns = self.stamps["started_ns"] + LIVENESS_DEADLINE_NS
        self.phase = "running"

    def _withhold_during_stall(self, child, now):
        """The receiver is inside a delayed durable write: withhold and stop.

        The stop request can only be acted on after the write returns, which is
        exactly the delivery gap this experiment measures and reports.
        """
        self.supervisor_stopped = True
        self.supervisor_action = STOP
        self.admission = "closed"
        self._request_stop(child, "stall")
        if child.stop_ns is not None:
            self.stamps.setdefault("stop_sent_ns", child.stop_ns)
        for other in self.children:
            if other is not child and other.fd is not None:
                self._request_stop(other, "stall")

    def _request_stop(self, child, reason):
        child.stopped = child.stopped or reason
        if child.channel is not None and child.stop_ns is None:
            try:
                child.channel.send(protocol.make(protocol.STOP_REQUEST,
                                                 reason="closed_by_supervisor"))
                child.stop_ns = self.clock()
            except (ProtocolError, OSError):
                pass

    # -- endings -----------------------------------------------------------
    def _finish_producers(self):
        """Once the attempt is over, release the producers instead of waiting."""
        for child in self.children:
            if child.script and child.fd is not None and child.stopped is None:
                self._request_stop(child, "attempt_over")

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
        receiver = self.by_label.get(RECEIVER_LABEL)
        if receiver is not None and receiver.exit_code is not None:
            self._finish_producers()
            if all(child.exit_code is not None for child in self.children):
                self.phase = "done"

    def _expire(self):
        """A monotonic deadline passed. Withhold, then stop the receiver."""
        now = self.clock()
        receiver = self.by_label.get(RECEIVER_LABEL)
        silent = (self.deadline_ns is not None and now >= self.deadline_ns
                  and self.phase == "running" and receiver is not None
                  and receiver.exit_code is None)
        if silent:
            self.withheld = True
            self.stop_reason = self.stop_reason or "receiver_silent"
            self.admission = "closed"
            self.supervisor_action = STOP
            self.supervisor_stopped = True
            self.stamps.setdefault("withheld_ns", now)
            self._terminate(receiver)
            self._finish_producers()
        else:
            self.stop_reason = self.stop_reason or "timeout"
            self.admission = "closed"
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
                # A killed child's socket can reset instead of ending cleanly.
                # That absence is recorded by the caller, never raised here:
                # this runs inside the finally of the attempt.
                return
            try:
                self._handle(child, msg)
            except (SupervisorError, ProtocolError, OSError):
                self.violation = self.violation or "invalid_frame"
                return

    def _shutdown(self):
        self._finish_producers()
        for child in self.children:
            self._drain(child)
        for child in self.children:
            self._terminate(child)
            self._forget(child)
        if self.listener is not None:
            self.fds.pop(self.listener.fileno(), None)
            self.listener.close()
            self.listener = None

    # -- the persistent owner stage -----------------------------------------
    def _owner_stage(self):
        """Drive the persistent owner lifecycle of a liveness case.

        Every owner is a child this supervisor spawned and holds by retained
        handle. The stage never clears an incident: it reopens the same
        directory, keeps admission closed while a suspect is unaccounted, and
        only then allows a retry under a fresh run ID and attempt with the old
        attempt still held. Every number below comes from an owner's own
        measurement or is reported as missing.
        """
        if self.registration is None:
            self.owner_error = "registration_rejected"
            return
        try:
            plan = self._owner_plan()
        except SupervisorError as exc:
            self.owner_error = exc.reason
            return
        held = []
        try:
            for index, request in enumerate(plan):
                try:
                    run = self._run_owner(index, request)
                except (SupervisorError, OSError) as exc:
                    self.owner_error = getattr(exc, "reason", None) or "child_error"
                    return
                if run.release is None:
                    continue  # a normal owner already ended and was measured
                held.append(run)
                if not self._owner_ready(run):
                    run.error = "owner_never_held"
        finally:
            for run in held:
                self._owner_finish(run)
        self.owner = self._owner_verdict()

    def _owner_plan(self):
        """The fixed owner sequence of a liveness case, by name.

        The first owner provisions the version-2 state directory; every later
        one reopens that same directory and never a fresh one, so an incident
        can not be cleared by starting over. A retry is only ever allowed
        under a fresh run ID and a fresh attempt.
        """
        first = self.registration["binding"]
        name = self.case.name
        if name == "clean_close":
            # The first owner leaves its run open on purpose; the second one
            # accounts it, resolves the host and admits a healthy fresh control.
            return (
                self._owner_request("own", True, first,
                                    records=liveness.MAX_RECORDS, admit=True),
                self._owner_request("own", False, first, complete=True,
                                    resolve=True, evidence=liveness.OWNER_EVIDENCE,
                                    fresh_run_id=uid(), fresh_request=True),
            )
        if name == "competing_owner":
            # The holder is still holding while the competitor is refused, and
            # is only released once that refusal has been reaped.
            return (
                self._owner_request("own", True, first,
                                    records=liveness.MAX_RECORDS, admit=True,
                                    hold=True),
                self._owner_request("compete", False, self._fresh_binding(2)),
            )
        if name == "owner_death_restart":
            # The first owner ends without closing, the second reopens the same
            # directory under a fresh ID and stays closed, and a third restart
            # confirms the residual rows were preserved rather than cleared.
            return (
                self._owner_request("abandon", True, first,
                                    records=liveness.MAX_RECORDS, admit=True),
                self._owner_request("own", False, self._fresh_binding(2),
                                    records=liveness.MAX_RECORDS, admit=True),
                self._owner_request("own", False, self._fresh_binding(3), admit=True),
            )
        raise SupervisorError("registration_rejected", f"no owner plan for {name}")

    def _owner_request(self, verb, provision, binding, *, records=0, admit=False,
                       complete=False, resolve=False, evidence=None,
                       fresh_run_id=None, fresh_request=False, hold=False):
        """One owner request, with every field of the allowlist present.

        ``binding`` is the binding of the run this owner serves: the mapping
        that was sent to the receiver for the registered attempt, or a fresh
        Binding for a retry. Either way it is checked against the core's own
        field list before it is used.
        """
        declared = binding if type(binding) is dict else asdict(binding)
        request = {"verb": verb, "provision": provision, "source": SOURCE,
                   "binding": dict(declared)}
        if verb == "compete":
            # A competitor declares no action: it is refused by the lock.
            return request
        request.update({"records": records, "admit": admit, "complete": complete,
                        "resolve": resolve, "evidence": evidence,
                        "fresh_run_id": fresh_run_id,
                        "fresh_request": fresh_request, "hold": hold})
        return request

    def _fresh_binding(self, attempt):
        """A binding for a retry: a fresh run ID, never a reused attempt."""
        name = self.case.name
        run_id = uid()
        return Binding(run_id, attempt,
                       digest(f"task:{name}".encode("utf-8")),
                       digest(f"source:{name}".encode("utf-8")),
                       digest(f"workload:{name}".encode("utf-8")),
                       RUNTIME,
                       digest(f"container:{name}:{run_id}".encode("utf-8")))

    def _run_owner(self, index, request):
        """Spawn one owner child. A held owner is returned before it ends."""
        if len(self.owners) >= liveness.MAX_OWNERS:
            raise SupervisorError("registration_rejected", "too many owners")
        self._write_json(self.run_dir / liveness.REQUEST_TEMPLATE.format(index=index),
                         request)
        log = self.run_dir / f"owner-{index}.log"
        stdin, release, held = subprocess.DEVNULL, None, None
        if request.get("hold"):
            # fd 0 of a held owner is this socketpair: one byte says the owner
            # holds the exclusive lock, the close says it may finish. The
            # ordering of the competition is the kernel's, not a timer's.
            release, held = socket.socketpair()
            stdin = held.fileno()
        with log.open("wb") as stream:
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "lab.peer.liveness",
                 str(self.run_dir), str(index)],
                cwd=str(ROOT), stdin=stdin, stdout=stream, stderr=stream,
                close_fds=True)
        if held is not None:
            # The child holds its own duplicate; the parent's copy is closed so
            # that a later close of the other end really is the release.
            held.close()
        run = OwnerRun(index=index, verb=request["verb"], process=process, log=log,
                       started_ns=self.clock(), release=release)
        if hasattr(os, "pidfd_open"):
            try:
                run.pidfd = os.pidfd_open(process.pid)
            except OSError:
                run.pidfd = None
        self.owners.append(run)
        if run.release is None:
            self._owner_finish(run)
        return run

    def _owner_ready(self, run):
        """Wait for a held owner to say it owns the lock. Bounded, event-driven."""
        try:
            readable, _, _ = select.select([run.release.fileno()], [], [], OWNER_WAIT_S)
        except (OSError, ValueError):
            return False
        if not readable:
            return False
        try:
            run.ready = os.read(run.release.fileno(), 1) == liveness.HOLD_READY
        except OSError:
            return False
        return run.ready

    def _owner_finish(self, run):
        """Release a held owner, acknowledge its exit and read its facts."""
        if run.release is not None:
            # Closing ends the hold: the owner may finish and exit.
            run.release.close()
            run.release = None
        self._owner_wait(run)
        # No descriptor of a finished owner outlives the stage: the pidfd is
        # closed even when the bound passed and the handle had to end it.
        self._close_owner_pidfd(run)
        self._read_owner_facts(run)

    def _owner_wait(self, run):
        """Block until one owner child exited, within a bound. Never guesses."""
        remaining = min(OWNER_WAIT_S, max(0.0, (self.budget_ns - self.clock()) / 1e9))
        if remaining <= 0:
            self._terminate_owner(run)
            return False
        timeout = OWNER_WAIT_S
        if run.pidfd is not None:
            try:
                readable, _, _ = select.select([run.pidfd], [], [], remaining)
            except (OSError, ValueError):
                readable = []
            if readable:
                # The kernel reported the exit of this retained child.
                self._close_owner_pidfd(run)
                timeout = 0.0
        try:
            run.exit_code = run.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._terminate_owner(run)
            return False
        run.exit_ns = self.clock()
        return True

    def _terminate_owner(self, run):
        """SIGTERM, then SIGKILL, by retained handle. Never any other process."""
        if run.process.poll() is not None:
            run.exit_code = run.process.poll()
            run.exit_ns = self.clock()
            return
        run.process.terminate()
        run.terminated = True
        for attempt in range(2):
            if attempt:
                run.process.kill()
            try:
                run.exit_code = run.process.wait(timeout=CHILD_WAIT_S)
                run.exit_ns = self.clock()
                return
            except subprocess.TimeoutExpired:
                continue
        # The bound passed twice: this owner refused to end. That is reported,
        # and no exit code is guessed for it.
        run.error = "owner_refused_to_end"

    def _close_owner_pidfd(self, run):
        if run.pidfd is not None:
            try:
                os.close(run.pidfd)
            except OSError:
                pass
            run.pidfd = None

    def _write_json(self, path, value):
        """One bounded, durable file. A short write is an error, not a retry."""
        data = memoryview(json.dumps(value, sort_keys=True).encode("utf-8"))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        try:
            while data:
                written = os.write(fd, data)
                if written <= 0:
                    raise OSError("the write made no progress")
                data = data[written:]
            os.fsync(fd)
        finally:
            os.close(fd)

    def _read_owner_facts(self, run):
        """Read one owner's measured facts. A missing result is a gap."""
        path = self.run_dir / liveness.RESULT_TEMPLATE.format(index=run.index)
        try:
            raw = path.read_bytes()
            if len(raw) > OWNER_RESULT_MAX_BYTES:
                raise OSError("the owner result is oversized")
            facts = json.loads(raw)
        except (OSError, ValueError):
            run.facts = None
            run.error = run.error or "owner_result_missing"
            return None
        run.facts = facts if type(facts) is dict else None
        if run.facts is None:
            run.error = run.error or "owner_result_shape"
        return run.facts

    def _owner_verdict(self):
        """The liveness expectations, each from a measurement, never assumed.

        A key stays None when its owner did not report it: a missing measurement
        is a gap, and the judge compares it against the allowlisted expectation
        instead of reading it as a zero.
        """
        verdict = {key: None for key in OWNER_KEYS}
        facts = [run.facts for run in self.owners]
        name = self.case.name
        if name == "clean_close" and len(facts) == 2 and all(facts):
            first, second = facts
            verdict["reconciled"] = (second["accounted"] is True
                                     and second["resolved"] is True)
            verdict["affected_run_held"] = first["run_id"] in second["affected"]
            verdict["fresh_control_admitted"] = second["fresh_admitted"] is True
        elif name == "competing_owner" and len(facts) == 2 and all(facts):
            holder, rival = facts
            refused = rival["refused"] is True and rival["error"] == "owner_lock_held"
            verdict["second_owner_refused"] = refused
            verdict["one_owner"] = bool(refused and holder["admitted"] is True
                                        and rival["run_id"] != holder["run_id"]
                                        and self.owners[0].exit_code == 0)
        elif name == "owner_death_restart" and len(facts) == 3 and all(facts):
            dead, retry, again = facts
            first_run = self.registration["run_id"]
            verdict["residual_preserved"] = (
                retry["residual_rows"] == dead["ingested"]
                and first_run in retry["residual_run_ids"])
            if retry["admitted"] is True:
                verdict["admission_after_death"] = "open"
            elif retry["admitted"] is False and retry["drained"] is True:
                verdict["admission_after_death"] = "closed"
            verdict["fresh_run_id_required"] = bool(
                retry["run_id"] != first_run
                and retry["attempt"] != self.registration["attempt"]
                and first_run in retry["suspects"]
                and first_run in retry["affected"]
                and verdict["admission_after_death"] == "closed")
            verdict["second_restart_residual"] = (
                again["drained"] is True and again["admitted"] is False
                and again["residual_rows"] == dead["ingested"]
                and first_run in again["residual_run_ids"])
        return verdict

    # -- measurement -------------------------------------------------------
    def _extra_liveness_credit(self):
        """True when a storage retry moved the watchdog beat. It must not."""
        seen = set()
        for msg in self.decisions:
            event_id = msg["event_id"]
            if event_id in seen and msg["stored"] and msg.get("beat"):
                return True
            seen.add(event_id)
        return False

    def _owner_admission(self):
        if self.case.stage != "liveness":
            return None
        required = {
            "clean_close": ("reconciled", "affected_run_held", "fresh_control_admitted"),
            "competing_owner": ("second_owner_refused", "one_owner"),
        }.get(self.case.name)
        if (not required or not self.owner or self.owner_error is not None
                or len(self.owners) != 2 or any(o.exit_code != 0 or o.error or o.terminated
                                                for o in self.owners)
                or not all(self.owner.get(k) is True for k in required)):
            return "closed"
        return "open"

    def report(self):
        """The measured facts of one case. Sanitized: no record content."""
        exit_msg = self.receiver_exit or {}
        result = self.result or {}
        registration = self.registration or {}
        stored_ids = [msg["event_id"] for msg in self.stored]
        faults = [msg for msg in self.not_stored
                  if msg["reason"] in ("save_failure", "queue_full")]
        action = result.get("action")
        receiver = self.by_label.get(RECEIVER_LABEL)
        observed = self.peer_verified or {}
        registered_uid = os.getuid()
        stall_end = exit_msg.get("stall_end_ns")
        stop_processed = exit_msg.get("stop_processed_ns")
        committed = exit_msg.get("committed")
        stored = len(self.stored)
        # Keep the legacy count of confirmed sends. An absent EXIT is
        # separately visible as unknown, never sufficient for admission.
        sent = exit_msg.get("acks")
        acks = sent if sent is not None else 0
        received = [c.acks_received for c in self.children if c.label != RECEIVER_LABEL]
        peer_acks = received[0] if len(received) == 1 else None
        counts_match = (stored > 0 and stored == len(set(stored_ids)) == committed
                        == sent == peer_acks == exit_msg.get("accepted")
                        == exit_msg.get("stored") == result.get("committed")
                        == result.get("accepted") == result.get("acks"))
        peer_clean = (action == HOLD and result.get("drain_host") is False
                      and self.phase == "done" and self.blocked is None
                      and self.supervisor_action is None and not self.withheld
                      and not self.supervisor_stopped and self.stop_reason is None
                      and self.violation is None and self.owner_error is None
                      and observed.get("matches") is True
                      and exit_msg.get("sealed_complete") is True
                      and exit_msg.get("verified") is True
                      and exit_msg.get("gap_visible") is False
                      and exit_msg.get("gate_drained") is False
                      and counts_match and not self.not_stored
                      and not any(m["action"] == STOP for m in self.decisions)
                      and receiver is not None and len(self.children) == 2
                      and all(c.exit_code == 0 and not c.terminated for c in self.children))
        owner = self._owner_admission()
        gap = not peer_clean or owner == "closed"
        self.admission = "closed" if gap else "open"
        owner_reason = None
        if owner == "closed":
            owner_reason = ("owner_death" if self.owner and
                            self.owner.get("admission_after_death") == "closed"
                            else "registration_rejected")
        report = {
            "case": self.case.name, "family": self.case.family,
            "stage": self.case.stage, "expect": dict(self.case.expect),
            "run_id": registration.get("run_id"),
            "attempt": registration.get("attempt"),
            "source": registration.get("source"),
            "source_epoch": registration.get("source_epoch"),
            "runtime": RUNTIME,
            "capabilities": (self.capabilities.as_dict()
                             if self.capabilities is not None else None),
            "transport": (self.transport.as_dict() if self.transport is not None
                          else None),
            "injections": dict(self.case.injections),
            "phase": self.phase, "stop_reason": self.stop_reason,
            "receiver_reason": exit_msg.get("reason"),
            "terminal_reason": self.stop_reason or owner_reason or exit_msg.get("reason"),
            "owner_admission": owner, "admission_after_peer": "open" if peer_clean else "closed",
            "receiver_ack_sends": sent, "producer_ack_receipts": peer_acks,
            "blocked": self.blocked, "violation": self.violation,
            "identity_verified": bool(observed.get("matches")),
            "observed_pid": observed.get("pid"),
            "observed_uid": observed.get("uid"),
            "expected_pid": observed.get("expected_pid"),
            "same_uid": (observed.get("uid") == registered_uid
                         if observed else None),
            "different_pid": (observed.get("pid") != observed.get("expected_pid")
                              if observed else None),
            "acks": acks,
            "stored_rows": stored,
            "unique_rows": len(set(stored_ids)),
            "accepted": exit_msg.get("accepted"),
            "committed": committed,
            "residual_rows": committed,
            "receiver_stored_rows": exit_msg.get("stored"),
            "storage_ack_mismatch": (exit_msg.get("stored") != stored or sent != stored
                                     or peer_acks != sent),
            "action": action, "rules": list(result.get("rules", [])),
            "drain_host": result.get("drain_host"),
            "sealed_complete": exit_msg.get("sealed_complete"),
            "gap_visible": gap, "admission": self.admission, "release": False,
            "supervisor_action": self.supervisor_action,
            "withheld": self.withheld,
            "child_terminated": any(child.terminated for child in self.children),
            "child_exit_recorded": (bool(self.children) and all(
                child.exit_code is not None for child in self.children)),
            "correlated_storage_faults": len(faults),
            "false_ack": (acks > committed) if committed is not None else None,
            "stop_visible": (action == STOP or self.supervisor_action == STOP
                             or any(msg["action"] == STOP for msg in self.decisions)),
            "stop_processed_ns": stop_processed, "stall_end_ns": stall_end,
            "stop_before_storage_possible": (None if stall_end is None
                                             or stop_processed is None
                                             else stop_processed < stall_end),
            "extra_liveness_credit": self._extra_liveness_credit(),
            "not_stored": [[msg["event_id"], msg["reason"]] for msg in self.not_stored],
            "frames": [{"sequence": msg["sequence"], "event_id": msg["event_id"],
                        "action": msg["action"], "stored": msg["stored"],
                        "accepted": msg["accepted"], "committed": msg["committed"],
                        "rules": list(msg["rules"]), "beat": msg.get("beat"),
                        "receiver_ns": msg.get("receiver_ns")}
                       for msg in self.decisions],
            "children": [{"label": child.label, "script": child.script,
                          "pid": child.process.pid, "stopped": child.stopped,
                          "hello_verified": child.hello is not None,
                          "exit_code": child.exit_code,
                          "terminated": child.terminated, "refused": child.refused,
                          "started_ns": child.started_ns, "stop_ns": child.stop_ns,
                          "exit_ns": child.exit_ns}
                         for child in self.children],
            "child_watch": "pidfd" if self.pidfd_available else "bounded_join",
            "messages": list(self.messages), "stamps": dict(self.stamps),
            "sent_ns": dict(self.sent_ns),
            "owner_stage": self.owner is not None,
            "owner_error": self.owner_error,
            "owner_runs": [{"index": run.index, "verb": run.verb,
                            "pid": run.process.pid, "ready": run.ready,
                            "exit_code": run.exit_code, "exit_ns": run.exit_ns,
                            "terminated": run.terminated, "error": run.error,
                            "started_ns": run.started_ns, "facts": run.facts}
                           for run in self.owners],
        }
        if self.owner is not None:
            # Only the measured liveness expectations are merged flat. The
            # owner's own facts stay under owner_runs, so an owner measurement
            # can never overwrite a peer one.
            report.update(self.owner)
        return report


def run_case(case_name, run_dir, *, transport_choice=None, clock=monotonic_ns):
    """Resolve one allowlisted case by name and run it. No other input exists."""
    case = scenarios.BY_NAME.get(case_name)
    if case is None:
        raise SupervisorError("invalid_frame", "case is not allowlisted")
    caps = transport.probe()
    chosen = transport_choice if transport_choice is not None else transport.choose(caps)
    supervisor = Supervisor(case, run_dir, transport_choice=chosen, clock=clock)
    supervisor.capabilities = caps
    return supervisor.run()
