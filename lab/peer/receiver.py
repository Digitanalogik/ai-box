"""One receiver process: pre-registered identity, bounded frames, truthful acks.

The receiver owns a core ``TrustedReceiver`` and a core ``Session``; it does not
copy or loosen either. What it adds is the part the in-process receiver cannot
show: the peer that writes is a *different process*, so its identity is matched
against the kernel credentials of the connecting socket (SO_PEERCRED) and never
against a field the peer sent.

Ordering is the whole point of the experiment:

1. the supervisor registers run ID, attempt, source, epoch, expected producer
   credentials and the injected test faults *before* any event is accepted;
2. only a peer whose kernel PID, UID and GID match that registration is bound;
3. an observation is evaluated, durably stored and acknowledged, in that order,
   and an acknowledgement is sent only after the durable write succeeded;
4. every end of attempt - seal frame, peer close, stop request, protocol
   violation, deadline - produces one explicit binding decision, so silence is
   never a success.

Injections are bounded test faults (a failed append, a full queue, a delayed
loop, a stalled fsync, an exit before the acknowledgement). They change no host
state and no shared file.
"""
import json
import os
import re
import select
import sys
from pathlib import Path
from time import monotonic_ns, sleep

from controller.policy import RULES, digest
from observe.events import validate
from observe.receiver import TrustedReceiver

from lab.peer import identity, protocol, scenarios, transport
from lab.peer.identity import IdentityError, validate_binding
from lab.peer.protocol import ProtocolError
from lab.peer.transport import Channel

# The receiver's own bound. The supervisor's liveness deadline is shorter and
# independent; whichever fires first ends the attempt.
SERVE_BUDGET_NS = 30 * 10**9
CONTROL_TIMEOUT_S = 10.0
MAX_PEERS = 2  # one registered producer plus at most one refused peer
_EVENT = re.compile(r"^[a-z_]{1,32}$")
_COVERAGE_GAP = RULES["coverage_gap"][0]
# A core health reason mapped onto this protocol's fixed reason allowlist, so
# a child can never put free text into a report.
_HEALTH_REASONS = {"save_failure": "save_failure", "queue_full": "queue_full",
                   "ambiguous": "invalid_frame", "heartbeat": "not_stored",
                   "session_gap": "session_gap", "lost": "not_stored",
                   "event_limit": "queue_full"}


def check_injections(data):
    """Validate injected test faults against the fixed allowlist and bounds."""
    if type(data) is not dict:
        raise IdentityError("injections")
    if len(data) > protocol.MAX_INJECTIONS:
        raise IdentityError("too many injections")
    checked = {}
    for name, value in data.items():
        if name not in scenarios.INJECTIONS:
            raise IdentityError(f"unlisted injection: {name}")
        kind, low, high = scenarios.INJECTIONS[name]
        if kind is bool:
            if type(value) is not bool:
                raise IdentityError(f"bad injection: {name}")
        elif type(value) is not int or not low <= value <= high:
            raise IdentityError(f"out of bounds: {name}")
        checked[name] = value
    return checked


def canonical(record):
    """The one canonical form used for digests, matching the core's."""
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")


class PeerReceiver:
    """Serves one registered producer over one private pathname socket."""

    def __init__(self, listening, registration, *, transport_choice=None,
                 queue_path=None, clock=monotonic_ns):
        if type(registration) is not dict:
            raise IdentityError("registration")
        self.clock = clock
        self.transport = transport_choice
        self.listening = listening
        expected = registration.get("expected")
        if type(expected) is not dict:
            raise IdentityError("expected credentials")
        self.expected = identity.PeerCredentials(expected["pid"], expected["uid"],
                                                 expected["gid"])
        self.binding = validate_binding(registration.get("binding"))
        self.source = registration.get("source")
        self.epoch = registration.get("source_epoch")
        if (registration.get("run_id") != self.binding.run_id
                or registration.get("attempt") != self.binding.attempt
                or self.source not in identity.SOURCES):
            # The registration and the binding must agree, or nothing is bound.
            raise IdentityError("registration disagrees with the binding")
        self.injections = check_injections(registration.get("injections") or {})
        self.queue_path = Path(queue_path) if queue_path is not None else \
            Path(registration.get("queue_path") or "journal.jsonl")
        options = {name: self.injections[name] for name in ("fail_appends", "max_entries")
                   if name in self.injections}
        # The core receiver and the core session, unchanged.
        self.receiver = TrustedReceiver(self.binding, {self.source: self.epoch},
                                        self.queue_path, clock=clock, **options)
        self._install_stall()
        self.control = None
        self.peer = None
        self.events = 0
        self.acks = 0
        self.stored_ids = []
        self.verified = False
        self.peers = 0
        self.observed = None
        self.violation = None
        self.reason = None
        self.result = None
        self.sealed_complete = None
        self.frames = []
        self.stall_entered_ns = None
        self.stall_end_ns = None
        self.stop_processed_ns = None
        self.gate_drained = False
        self.exited_early = None
        self.stop_before_peer = False
        self.unsealed_gap = False
        self.peer_gone = False
        self.exit_reason = None

    # -- control channel ---------------------------------------------------
    def _send_control(self, msg):
        self.control.send(msg)

    def _note(self, reason, **fields):
        try:
            self._send_control(protocol.make(protocol.NOTE, reason=reason,
                                             receiver_ns=self.clock(), **fields))
        except (ProtocolError, OSError):
            # A supervisor that went away is caught by its own deadline.
            pass

    def _install_stall(self):
        """Delay the real append call, never the decision that precedes it."""
        stall_ms = self.injections.get("stall_ms")
        if not stall_ms:
            return
        receiver = self

        def stalled(record):
            receiver.stall_entered_ns = receiver.clock()
            receiver._note("stall_entered", stall_ms=stall_ms)
            sleep(stall_ms / 1000.0)
            receiver.stall_end_ns = receiver.clock()
            return receiver._real_append(record)

        receiver._real_append = receiver.receiver.queue.append
        receiver.receiver.queue.append = stalled

    # -- peer acceptance ---------------------------------------------------
    def _wait_peer(self, deadline):
        """Accept one connection and match its kernel credentials."""
        while True:
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise ProtocolError("receiver_deadline", "no peer connected")
            readable, _, _ = select.select([self.listening.fileno(),
                                            self.control.fileno()], [], [],
                                           remaining / 1e9)
            if self.control.fileno() in readable:
                msg = self.control.recv()
                if msg["kind"] == protocol.STOP_REQUEST:
                    self._remember_stop()
                    self.stop_before_peer = True
                    return None
                raise ProtocolError("invalid_frame", f"unexpected {msg['kind']}")
            conn, _ = self.listening.accept()
            channel = Channel(conn, self.transport, timeout=CONTROL_TIMEOUT_S)
            self.peers += 1
            if self.peers > MAX_PEERS:
                channel.close()
                raise ProtocolError("invalid_frame", "too many peers")
            credentials = channel.peer_credentials()
            self.observed = credentials
            matches = (credentials.pid == self.expected.pid
                       and credentials.uid == self.expected.uid
                       and credentials.gid == self.expected.gid)
            self._send_control(protocol.make(
                protocol.PEER_VERIFIED, pid=credentials.pid, uid=credentials.uid,
                gid=credentials.gid, expected_pid=self.expected.pid, matches=matches))
            if not matches:
                # The declared fields of every frame are irrelevant here: the
                # kernel credentials of the connecting process do not match.
                self.violation = "peer_identity_mismatch"
                self._note("peer_identity_mismatch")
                channel.close()
                return None
            self.verified = True
            return channel

    def _remember_stop(self):
        self.stop_processed_ns = self.clock()

    # -- the attempt -------------------------------------------------------
    def serve(self, control, budget_ns=SERVE_BUDGET_NS):
        """Run one attempt to an explicit end. Returns the measured report."""
        self.control = control
        deadline = self.clock() + budget_ns
        channel = None
        reason = "stopped"
        try:
            if self.injections.get("block_ms"):
                # An injected unresponsive receiver: bounded, and reported as
                # such instead of being waited away silently.
                sleep(self.injections["block_ms"] / 1000.0)
            channel = self._wait_peer(deadline)
            if channel is None:
                # Refused at accept, or stopped before any peer: the refusal
                # reason is the terminal reason, never a silent success.
                reason = self.violation or "stopped"
            elif self.exited_early is None:
                reason = self._serve_frames(channel, deadline)
        except ProtocolError as exc:
            self.violation = self.violation or exc.reason
            self._note(exc.reason)
            reason = (exc.reason if exc.reason in protocol.NOTE_REASONS
                      else "protocol_error")
        except OSError:
            self.violation = self.violation or "child_error"
            reason = "child_error"
        finally:
            if channel is not None:
                channel.close()
            self.exit_reason = reason
            if self.exited_early is None:
                self._seal(reason, complete=self._ran_normally(reason))
            else:
                # The receiver committed a row and left before acknowledging
                # it. No second seal is attempted: the unsealed session is a
                # measured gap, and the residual row stays on disk.
                self.unsealed_gap = True
            self.gate_drained = bool(self.receiver.gate.drained)
        return self.report()

    def _ran_normally(self, reason):
        """True only when a verified peer ran and the attempt reached its seal.

        A refusal, a stop before the peer, an early exit or a framing fault is
        never a complete run, so the seal is reported as incomplete.
        """
        return (reason == "stopped" and self.verified and self.peer is not None
                and not self.stop_before_peer)

    def _serve_frames(self, channel, deadline):
        self.peer = channel
        while True:
            remaining = deadline - self.clock()
            if remaining <= 0:
                return "receiver_deadline"
            readable, _, _ = select.select([channel.fileno(),
                                            self.control.fileno()], [], [],
                                           remaining / 1e9)
            if self.control.fileno() in readable:
                msg = self.control.recv()
                if msg["kind"] == protocol.STOP_REQUEST:
                    self._remember_stop()
                    self._note("stopped")
                    return "closed_by_supervisor"
                raise ProtocolError("invalid_frame", f"unexpected {msg['kind']}")
            try:
                frame = channel.recv()
            except ProtocolError as exc:
                self.violation = self.violation or exc.reason
                self._note(exc.reason)
                if exc.reason == "unexpected_eof":
                    # No final frame. Silence is never a success: the attempt
                    # is reported as incomplete and admission stays closed.
                    return "unexpected_eof" if self.events == 0 else "no_final_frame"
                return (exc.reason if exc.reason in protocol.NOTE_REASONS
                        else "protocol_error")
            if frame["kind"] != protocol.OBSERVATION:
                self.violation = "invalid_frame"
                self._note("invalid_frame")
                return "invalid_frame"
            outcome = self._ingest(frame)
            if outcome == "exit_before_ack":
                self.exited_early = "receiver_exited"
                return "receiver_exited"
            if outcome == "peer_gone":
                return "no_final_frame"
            if outcome == "sealed":
                return "stopped"

    # -- one frame ---------------------------------------------------------
    def _send_peer(self, msg):
        """One frame to the peer. A peer that went away is reported, not assumed."""
        try:
            self.peer.send(msg)
            return True
        except OSError:
            self.peer_gone = True
            return False

    def _not_stored_reason(self, health_before):
        """Map a core health reason onto this protocol's fixed allowlist."""
        health = self.receiver.health
        if len(health) > health_before:
            return _HEALTH_REASONS.get(health[-1].reason, "not_stored")
        return "not_stored"

    def _ingest(self, frame):
        """Evaluate, store and acknowledge one frame, or refuse it explicitly."""
        envelope, record = frame["envelope"], frame["record"]
        if envelope["sequence"] != record["sequence"]:
            raise ProtocolError("invalid_frame", "envelope disagrees with the record")
        self.events += 1
        # The kernel credentials were matched at accept; this binds the record
        # to the pre-registered channel register before any normalization.
        bound = self.receiver.verify_peer(self.source, record)
        event_id, sequence = record["event_id"], record["sequence"]
        beat_before = self.receiver.watchdog.beats.get(self.source)
        committed_before = self.receiver.queue.committed
        health_before = len(self.receiver.health)
        now = self.clock()
        self.receiver.ingest(self.source, record, now_ns=now)
        committed = self.receiver.queue.committed
        stored = committed > committed_before
        beat_moved = self.receiver.watchdog.beats.get(self.source) != beat_before
        if stored and self.injections.get("exit_before_ack") and self.acks == 0:
            # The row is durable but the acknowledgement is never sent, and the
            # writer lock is released so a restart can reopen the same journal.
            # The durable row is still counted as stored: a row with no backing
            # acknowledgement has to stay visible, never disappear from the
            # receiver's own accounting.
            self.stored_ids.append(event_id)
            self.receiver.close()
            return "exit_before_ack"
        if stored:
            self.stored_ids.append(event_id)
            row = digest(canonical(record))
            # The acknowledgement is counted only when the peer actually
            # received it. A durable row whose acknowledgement could not be
            # delivered stays durable and unacknowledged, never a false ack.
            if self._send_peer(protocol.make(
                    protocol.DURABLE_ACK, event_id=event_id, sequence=sequence,
                    row_digest=row, committed=committed)):
                self.acks += 1
            self._send_control(protocol.make(
                protocol.STORED, event_id=event_id, sequence=sequence,
                row_digest=row, committed=committed, receiver_ns=self.clock()))
        else:
            reason = ("peer_binding" if not bound
                      else self._not_stored_reason(health_before))
            self._send_peer(protocol.make(protocol.NOT_STORED, event_id=event_id,
                                          sequence=sequence, reason=reason,
                                          receiver_ns=self.clock()))
            self._send_control(protocol.make(
                protocol.NOT_STORED, event_id=event_id, sequence=sequence,
                reason=reason, receiver_ns=self.clock()))
        status = self.receiver.status()
        event = record["event"] if _EVENT.fullmatch(str(record.get("event", ""))) else "unlisted"
        self.frames.append({"sequence": sequence, "event": event, "stored": stored,
                            "beat_moved": beat_moved, "bound": bound,
                            "accepted": status["accepted"], "committed": committed})
        self._send_control(protocol.make(
            protocol.DECISION, event_id=event_id, sequence=sequence,
            action=status["action"], stored=stored, accepted=status["accepted"],
            committed=committed, rules=list(status["rules"]), beat=beat_moved,
            receiver_ns=self.clock()))
        if self.peer_gone:
            # The peer connection ended mid-attempt. The durable rows stay and
            # stay reported, but there is no final frame, so the attempt ends
            # as an explicit incompleteness instead of an assumed success.
            return "peer_gone"
        if stored and bound and record["event"] == "source_sealed":
            return "sealed"
        return "continue"

    # -- the binding decision ----------------------------------------------
    def _seal(self, reason, *, complete):
        """One explicit decision per attempt. Silence is never a result."""
        if self.reason is not None:
            return
        self.reason = reason
        self.sealed_complete = bool(complete)
        try:
            self.result = self.receiver.seal(complete=complete,
                                             verified=self.verified,
                                             export_validated=False)
        except (OSError, ValueError, RuntimeError) as exc:
            # A seal that cannot be completed is a gap, never a release. The
            # missing decision stays missing instead of being invented.
            self.result = None
            self.violation = self.violation or "save_failure"
            self._note("save_failure")
            return
        try:
            frame = protocol.make(
                protocol.RESULT, action=self.result.action,
                rules=list(self.result.rules), drain_host=self.result.drain_host,
                accepted=self.receiver.accepted,
                committed=self.receiver.queue.committed, acks=self.acks,
                receiver_ns=self.clock())
        except (ProtocolError, TypeError) as exc:
            # A decision that cannot be framed is not reported as a decision.
            # The gap stays visible instead of being replaced by a guess.
            self.result = None
            self.violation = self.violation or "invalid_frame"
            self._note("invalid_frame")
            return
        try:
            self._send_control(frame)
        except (ProtocolError, OSError):
            # A supervisor that went away is caught by its own deadline.
            pass

    def report(self):
        """Measured facts of this attempt. No record content, no host state."""
        result = self.result
        rules = list(result.rules) if result is not None else []
        gap = bool(self.violation or self.gate_drained or self.unsealed_gap
                   or _COVERAGE_GAP in rules)
        return {
            "events": self.events,
            "acks": self.acks,
            "stored_rows": len(set(self.stored_ids)),
            "unique_rows": len(set(self.stored_ids)),
            "accepted": self.receiver.accepted,
            "committed": self.receiver.queue.committed,
            "verified": self.verified,
            "peers": self.peers,
            "violation": self.violation,
            "reason": self.reason or self.exit_reason,
            "sealed_complete": self.sealed_complete,
            "receiver_action": result.action if result is not None else None,
            "rules": rules,
            "drain_host": result.drain_host if result is not None else None,
            "gap_visible": gap,
            "gate_drained": self.gate_drained,
            "frames": list(self.frames),
            "observed": self.observed.as_dict() if self.observed is not None else None,
            "expected": self.expected.as_dict(),
            "stall_entered_ns": self.stall_entered_ns,
            "stall_end_ns": self.stall_end_ns,
            "stop_processed_ns": self.stop_processed_ns,
            "injections": dict(self.injections),
            "exited_early": self.exited_early,
        }


def _wait_registration(control):
    """Block until the supervisor registers this receiver. No polling."""
    while True:
        msg = control.recv()
        if msg["kind"] == protocol.REGISTER:
            return msg
        if msg["kind"] == protocol.STOP_REQUEST:
            raise ProtocolError("closed_by_supervisor", "stopped before registration")
        raise ProtocolError("invalid_frame", f"unexpected {msg['kind']}")


def _exit_fields(report):
    """The seal summary. A stage that never happened stays absent, not zero."""
    fields = {"events": report["events"], "acks": report["acks"],
              "verified": report["verified"],
              "reason": report["reason"] or "stopped",
              "receiver_ns": monotonic_ns()}
    for name, key in (("stored", "stored_rows"), ("accepted", "accepted"),
                      ("committed", "committed"), ("unique_rows", "unique_rows"),
                      ("sealed_complete", "sealed_complete"),
                      ("gap_visible", "gap_visible"), ("gate_drained", "gate_drained"),
                      ("stall_entered_ns", "stall_entered_ns"),
                      ("stall_end_ns", "stall_end_ns"),
                      ("stop_processed_ns", "stop_processed_ns")):
        value = report.get(key)
        if value is not None:
            fields[name] = value
    return fields


def _blocked(exc):
    """A blocked capability is reported, never worked around."""
    sys.stderr.write(json.dumps({"blocked": exc.as_dict()}) + "\n")


def main(argv):
    """Receiver process entry point: one private run directory, no arguments."""
    if len(argv) != 1:
        return 2
    run_dir = Path(argv[0])
    control = None
    listening = None
    try:
        caps = transport.probe()
        chosen = transport.choose(caps)
        control = Channel(transport.connect(run_dir / "control.sock", chosen),
                          chosen, timeout=CONTROL_TIMEOUT_S)
        control.send(protocol.make(protocol.HELLO, role="receiver",
                                   transport=chosen.kind, pid=os.getpid()))
        # Bound the peer socket before the registration arrives, so a producer
        # can never reach an unbound name and the supervisor can spawn on READY.
        listening = transport.listen(run_dir / "peer.sock", chosen)
        control.send(protocol.make(protocol.READY, transport=chosen.kind,
                                   socket=str(run_dir / "peer.sock"),
                                   receiver_ns=monotonic_ns()))
        registration = _wait_registration(control)
        receiver = PeerReceiver(listening, registration, transport_choice=chosen,
                                queue_path=run_dir / "journal.jsonl")
        control.send(protocol.make(protocol.REGISTERED,
                                   run_id=receiver.binding.run_id,
                                   attempt=receiver.binding.attempt,
                                   source=receiver.source,
                                   source_epoch=receiver.epoch, epoch_matches=True))
        report = receiver.serve(control)
        try:
            control.send(protocol.make(protocol.EXIT, **_exit_fields(report)))
        except (ProtocolError, OSError):
            return 1
        return 0
    except transport.BlockedCapability as exc:
        _blocked(exc)
        return 4
    except IdentityError:
        _refuse(control, "registration_rejected")
        return 1
    except ProtocolError as exc:
        _refuse(control, exc.reason)
        return 1
    except OSError:
        return 1
    finally:
        if listening is not None:
            listening.close()
        if control is not None:
            control.close()


def _refuse(control, reason):
    """Tell the supervisor why this receiver could not serve the attempt."""
    if reason not in protocol.NOTE_REASONS:
        reason = "protocol_error"
    try:
        control.send(protocol.make(protocol.EXIT, events=0, acks=0, verified=False,
                                   reason=reason, receiver_ns=monotonic_ns()))
    except (ProtocolError, OSError, AttributeError):
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
