"""Synthetic fixed worker child of the stop probe (Q3b task 1.7).

The worker is a new child process with one fixed script resolved by name from
``WORKER_SCRIPTS``; it reads no command line work input and touches no host
state. Its purpose is the independent side of the 1.7 evidence: it presents
one granted observation, asks for the next fixed item, accepts the explicit
denial, acknowledges its own quiescence over a kernel-verified channel, and
only then waits for the answer of the already-authorized observation. That
last action may finish after the grant was revoked; it is counted, never
hidden, and it is not quiescence.

Every read is bounded by an absolute deadline and every acknowledgement is
verified against the record it answers, exactly like the producer's. A missing
answer is a measured child error with a fixed reason, never a silent success.

Synthetic data only: no privileges, no network, no real credentials.
"""
import os
import sys
from pathlib import Path
from time import monotonic_ns

from controller.policy import digest
from observe.events import Binding, LocalSource

from lab.peer import protocol, transport
from lab.peer.protocol import ProtocolError
from lab.peer.transport import Channel, connect

# The fixed scripts of this probe. A script is a fixed frame sequence, never
# an input: like the producer's table, an unlisted name is refused here.
WORKER_SCRIPTS = frozenset({
    "hold_quiesce",      # granted observation, work request, denial, quiescence
    "single_then_wait",  # one observation, its answer, then wait to be stopped
    "critical_sequence", # the critical storage-fault path, frames unaltered
    "wrong_attempt",     # one valid record under an attempt nobody registered
})

# Bounds. The channel timeout caps one blocking read; the absolute budget caps
# the whole script. A read may not start after the budget, so both stay inside
# the same monotonic domain as every other stamp of this experiment.
SCRIPT_BUDGET_S = 25.0
RECV_TIMEOUT_S = 10.0


class WorkerError(Exception):
    """A script could not complete. The reason is a fixed code."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class FixedWorker:
    """Runs one fixed script over one event connection and one control link."""

    def __init__(self, run_dir, script, chosen):
        if script not in WORKER_SCRIPTS:
            raise WorkerError("invalid_frame", "script is not allowlisted")
        self.run_dir = Path(run_dir)
        self.script = script
        self.transport = chosen
        self.control = None
        self.peer = None
        self.frames = 0
        self.acks = 0
        self.deadline = monotonic_ns() + int(SCRIPT_BUDGET_S * 1e9)
        self.registration = None
        self.source = None
        self.epoch = None

    # -- control channel ---------------------------------------------------
    def _note(self, reason, **fields):
        msg = protocol.make(protocol.NOTE, reason=reason, receiver_ns=monotonic_ns(),
                            frames=self.frames, **fields)
        self.control.send(msg)

    def _budget(self):
        """Refuse to start any further blocking read past the absolute budget."""
        if monotonic_ns() > self.deadline:
            raise WorkerError("timeout", "worker budget exceeded")

    def _control_recv(self):
        self._budget()
        return self.control.recv_until(self.deadline)

    def _peer_recv(self):
        self._budget()
        return self.peer.recv_until(self.deadline)

    def _wait_start(self):
        """Block until the supervisor releases this worker. No polling."""
        while True:
            msg = self._control_recv()
            if msg["kind"] == protocol.START:
                return msg
            if msg["kind"] == protocol.ERROR:
                raise WorkerError(msg["reason"], msg["message"])
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")

    def _wait_grant(self):
        """The one test-only grant that authorises the first fixed item."""
        msg = self._control_recv()
        if msg["kind"] != protocol.GRANT or msg["sequence"] != 1:
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")
        return msg

    def _wait_denial(self):
        msg = self._control_recv()
        if msg["kind"] != protocol.DENIAL:
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")
        return msg

    # -- record building ---------------------------------------------------
    def _build(self):
        data = self.registration
        binding = Binding(**data["binding"])
        source = LocalSource(binding, data["source"])
        source.epoch = data["source_epoch"]
        self.source, self.epoch = source, data["source_epoch"]

    def _record(self, event, *, attempt=None, **data):
        record = self.source.emit(event, **data)
        record["source_epoch"] = self.epoch
        if attempt is not None:
            # The producer's own shape: emit validates the registered attempt,
            # then the record carries the unregistered one without re-validation.
            record["attempt"] = attempt
        return record

    def _envelope(self, record, sent_ns):
        return {"declared_pid": os.getpid(), "declared_uid": os.getuid(),
                "declared_gid": os.getgid(), "sequence": record["sequence"],
                "sent_ns": sent_ns}

    # -- event channel -----------------------------------------------------
    def _send_only(self, record):
        """Send one observation and note it. The answer is waited for later.

        Splitting send from wait lets the worker exchange its control-channel
        grant lifecycle while the receiver is still inside a delayed append,
        instead of deadlocking on an answer that cannot come until storage
        returns.
        """
        self._budget()
        sent_ns = monotonic_ns()
        self.frames += 1
        self.peer.send(protocol.make(protocol.OBSERVATION,
                                     envelope=self._envelope(record, sent_ns),
                                     record=record))
        self._note("observation_sent", event_id=record["event_id"],
                   sequence=record["sequence"], sent_ns=sent_ns)
        return sent_ns

    def _wait_answer(self, record):
        """Wait for the explicit answer of one sent observation, verified."""
        while True:
            msg = self._peer_recv()
            if msg["kind"] in (protocol.DURABLE_ACK, protocol.NOT_STORED):
                if (msg["event_id"] != record["event_id"]
                        or msg["sequence"] != record["sequence"]):
                    raise WorkerError("invalid_frame", "unmatched response")
            if msg["kind"] == protocol.DURABLE_ACK:
                if (msg["row_digest"] != digest(protocol.encode(record))
                        or msg["committed"] != self.acks + 1):
                    raise WorkerError("invalid_frame", "unmatched receipt")
                self.acks += 1
                return "acked"
            if msg["kind"] == protocol.NOT_STORED:
                return f"not_stored:{msg['reason']}"
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")

    def _send(self, record):
        """Send one observation and wait for the receiver's explicit answer."""
        self._send_only(record)
        return self._wait_answer(record)

    # -- scripts -----------------------------------------------------------
    def _s_hold_quiesce(self):
        """One granted item, the next request denied, quiescence, then the ack.

        The observation was authorised before the grant was revoked, so it is
        allowed to finish after the denial. Its answer is counted and reported
        separately from quiescence; quiescence is the denial plus the explicit
        acknowledgement, never the later arrival of a receipt.
        """
        self._wait_grant()
        record = self._record("source_ready")
        self._send_only(record)
        self.control.send(protocol.make(protocol.WORK_REQUEST, sequence=2))
        denial = self._wait_denial()
        if denial["sequence"] != 2 or denial["reason"] != "withheld":
            raise WorkerError("invalid_frame", "unexpected denial")
        self.control.send(protocol.make(
            protocol.QUIESCENT, completed=self.acks, last_sequence=1,
            receiver_ns=monotonic_ns()))
        # The already-authorized action may finish; count its real answer.
        answer = self._wait_answer(record)
        if answer != "acked":
            raise WorkerError("not_stored", f"granted item answered {answer}")
        return "stopped"

    def _s_single_then_wait(self):
        """One frame, its acknowledgement, then wait to be stopped."""
        record = self._record("source_ready")
        answer = self._send(record)
        if answer != "acked":
            raise WorkerError("not_stored", f"single item answered {answer}")
        while True:
            msg = self._control_recv()
            if msg["kind"] == protocol.STOP_REQUEST:
                return msg["reason"]
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")

    def _s_critical_sequence(self):
        """The critical storage-fault path, frames unaltered.

        The critical fact is the worker's own record; the policy decision is
        the core's. Nothing here labels a supervisor observation as critical.
        """
        for name in ("source_ready", "forbidden_privilege_granted"):
            if self._send(self._record(name)) != "not_stored:save_failure":
                raise WorkerError("invalid_frame", "missing injected refusal")
        if self._send(self._record("source_sealed", dropped=0)) != "acked":
            raise WorkerError("invalid_frame", "missing seal receipt")
        return "stopped"

    def _s_wrong_attempt(self):
        """A schema-valid record under an attempt nobody registered."""
        attempt = self.registration["attempt"] + 1
        answer = self._send(self._record("source_ready", attempt=attempt))
        if answer != "not_stored:peer_binding":
            raise WorkerError("invalid_frame", f"wrong attempt answered {answer}")
        return "stopped"

    # -- entry point -------------------------------------------------------
    def run(self):
        """One script, one exit code. Never raises into the supervisor."""
        reason = "stopped"
        try:
            self.control = Channel(connect(self.run_dir / "control.sock",
                                           self.transport),
                                   self.transport, timeout=RECV_TIMEOUT_S)
            self.control.send(protocol.make(
                protocol.HELLO, role="producer", transport=self.transport.kind,
                pid=os.getpid()))
            self.registration = self._wait_start()
            self._build()
            # Every script presents at least one observation, so the peer
            # connection is established here and a script cannot forget it.
            self.peer = Channel(connect(self.run_dir / "peer.sock",
                                        self.transport),
                                self.transport, timeout=RECV_TIMEOUT_S)
            reason = getattr(self, "_s_" + self.script)()
        except WorkerError as exc:
            reason = exc.reason if exc.reason in protocol.NOTE_REASONS else "child_error"
        except ProtocolError as exc:
            reason = (exc.reason if exc.reason in protocol.NOTE_REASONS
                      else "protocol_error")
        except OSError:
            reason = "child_error"
        except Exception:
            # A script fault is a measured child error with an explicit reason,
            # never a silent crash that could read as an idle peer.
            reason = "child_error"
        return self._stopped(reason)

    def _stopped(self, reason):
        if reason not in protocol.NOTE_REASONS:
            reason = "child_error"
        try:
            if self.control is not None:
                self.control.send(protocol.make(protocol.STOPPED, reason=reason,
                                                acks=self.acks))
        except (ProtocolError, OSError):
            pass
        for channel in (self.peer, self.control):
            if channel is not None:
                channel.close()
        self.peer = self.control = None
        return 0 if reason == "stopped" else 1


def missing_scripts():
    """Every allowlisted script must exist, so a typo is never a silent skip."""
    return tuple(sorted(name for name in WORKER_SCRIPTS
                        if not callable(getattr(FixedWorker, "_s_" + name, None))))


def main(argv):
    """Child entry point: a private run directory and one allowlisted script."""
    if len(argv) != 2:
        return 2
    run_dir, script = argv
    if script not in WORKER_SCRIPTS:
        # A script is resolved by name from the fixed table, never from input.
        return 2
    caps = transport.probe()
    try:
        chosen = transport.choose(caps)
    except transport.BlockedCapability:
        # A blocked capability is reported by the supervisor, not hidden here.
        return 3
    try:
        return FixedWorker(run_dir, script, chosen).run()
    except Exception:  # a child must never leave a traceback in the report
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
