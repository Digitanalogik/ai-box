"""Synthetic producer child: one fixed script, no user input, no host state.

The producer connects to the supervisor's control socket, waits for the
registration the supervisor already fixed, and only then connects to the
receiver's peer socket. It never decides its own identity: run ID, attempt,
source, epoch and the binding come from the registration, and the envelope's
declared fields are never used to prove anything (the receiver matches kernel
credentials instead).

Every script is bounded: a fixed number of frames, a fixed byte bound, a
receive timeout and a hard wall-clock budget. The producer waits for an
explicit answer per frame - a durable acknowledgement or an explicit
"not stored" - so no script depends on a timing race.
"""
import os
import sys
from pathlib import Path
from time import monotonic_ns

from controller.policy import digest
from observe.events import Binding, LocalSource, uid, validate

from lab.peer import protocol, scenarios, transport
from lab.peer.protocol import ProtocolError
from lab.peer.transport import Channel, connect

# A producer that has not finished inside this budget is a failed attempt.
SCRIPT_BUDGET_S = 25.0
ACK_TIMEOUT_S = 10.0
STARTUP_TIMEOUT_S = 20.0


class ProducerError(Exception):
    """A script could not complete. The reason is a fixed code."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class SyntheticProducer:
    """Runs one allowlisted script over one event connection."""

    def __init__(self, run_dir, script, chosen):
        if script not in scenarios.SCRIPTS:
            raise ProducerError("invalid_frame", "script is not allowlisted")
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
        self.declared_pid = os.getpid()

    # -- control channel ---------------------------------------------------
    def _note(self, reason, **fields):
        msg = protocol.make(protocol.NOTE, reason=reason, receiver_ns=monotonic_ns(),
                            frames=self.frames, **fields)
        self.control.send(msg)

    def _wait_start(self):
        """Block until the supervisor releases this producer. No polling."""
        while True:
            msg = self.control.recv()
            if msg["kind"] == protocol.START:
                return msg
            if msg["kind"] == protocol.ERROR:
                raise ProducerError(msg["reason"], msg["message"])
            raise ProducerError("invalid_frame", f"unexpected {msg['kind']}")

    # -- record building ---------------------------------------------------
    def _build(self):
        data = self.registration
        binding = Binding(**data["binding"])
        source = LocalSource(binding, data["source"])
        # The epoch is controller-assigned. LocalSource is reused only as the
        # envelope builder so the lab carries no second copy of the shape.
        source.epoch = data["source_epoch"]
        self.source, self.epoch = source, data["source_epoch"]

    def _record(self, event, sequence, **data):
        record = self.source.emit(event, **data)
        record["source_epoch"] = self.epoch
        if self.script == "stale_epoch":
            record["source_epoch"] = uid()  # valid shape, unregistered epoch
        if self.script == "wrong_attempt":
            record["attempt"] = self.registration["attempt"] + 1
        validate(record)
        return record

    def _envelope(self, record, sent_ns):
        return {"declared_pid": self.declared_pid, "declared_uid": os.getuid(),
                "declared_gid": os.getgid(), "sequence": record["sequence"],
                "sent_ns": sent_ns}

    # -- event channel -----------------------------------------------------
    def _send(self, record):
        """Send one observation and wait for the receiver's explicit answer."""
        if monotonic_ns() > self.deadline:
            raise ProducerError("timeout", "script budget exceeded")
        sent_ns = monotonic_ns()
        self.frames += 1
        self.peer.send(protocol.make(protocol.OBSERVATION,
                                     envelope=self._envelope(record, sent_ns),
                                     record=record))
        self._note("observation_sent", event_id=record["event_id"],
                   sequence=record["sequence"], sent_ns=sent_ns)
        while True:
            msg = self.peer.recv()
            if msg["kind"] in (protocol.DURABLE_ACK, protocol.NOT_STORED):
                if (msg["event_id"] != record["event_id"]
                        or msg["sequence"] != record["sequence"]):
                    raise ProducerError("invalid_frame", "unmatched response")
            if msg["kind"] == protocol.DURABLE_ACK:
                if (msg["row_digest"] != digest(protocol.encode(record))
                        or msg["committed"] != self.acks + 1):
                    raise ProducerError("invalid_frame", "unmatched receipt")
                self.acks += 1
                return "acked"
            if msg["kind"] == protocol.NOT_STORED:
                return f"not_stored:{msg['reason']}"
            raise ProducerError("invalid_frame", f"unexpected {msg['kind']}")

    def _close_peer(self):
        if self.peer is not None:
            self.peer.close()
            self.peer = None

    # -- connection helpers ------------------------------------------------
    def _connect_control(self):
        try:
            conn = connect(self.run_dir / "control.sock", self.transport)
        except OSError as exc:
            raise ProducerError("registration_rejected", type(exc).__name__) from exc
        self.control = Channel(conn, self.transport, timeout=STARTUP_TIMEOUT_S)

    def _connect_peer(self):
        try:
            conn = connect(self.run_dir / "peer.sock", self.transport)
        except OSError as exc:
            raise ProducerError("registration_rejected", type(exc).__name__) from exc
        self.peer = Channel(conn, self.transport, timeout=ACK_TIMEOUT_S)

    def _wait_stop(self):
        """Block on the control channel until the supervisor stops this producer."""
        while True:
            msg = self.control.recv()
            if msg["kind"] == protocol.STOP_REQUEST:
                return msg["reason"]
            raise ProducerError("invalid_frame", f"unexpected {msg['kind']}")

    def _stopped(self, reason):
        if reason not in protocol.NOTE_REASONS:
            reason = "child_error"
        try:
            if self.control is not None:
                self.control.send(protocol.make(protocol.STOPPED, reason=reason, acks=self.acks))
        except (ProtocolError, OSError):
            pass
        self._close_peer()
        if self.control is not None:
            self.control.close()
            self.control = None
        return 0 if reason == "stopped" else 1

    # -- scripts -----------------------------------------------------------
    def _s_standard(self):
        """Two valid frames and a seal, each waiting for its own answer."""
        self._expect(self._send(self._record("source_ready", 1)), "acked")
        self._expect(self._send(self._record(
            "write_denied", 2, operation="openat", target_class="read_only_root",
            errno="EROFS", proof="syscall_exit")), "acked")
        self._expect(self._send(self._record("source_sealed", 3, dropped=0)), "acked")

    def _s_silent(self):
        """Registers, then waits. Never connects to the peer socket."""
        self._wait_stop()

    def _s_impostor(self):
        """A valid record from a process that was never registered.

        The declared identity is the registered one, so only the kernel
        credentials of the connecting process can tell the two apart. The
        receiver closes the connection when it refuses them, which ends the
        wait deterministically instead of on a timer.
        """
        record = self._record("source_ready", 1)
        sent_ns = monotonic_ns()
        self.frames += 1
        try:
            self.peer.send(protocol.make(protocol.OBSERVATION,
                                         envelope=self._envelope(record, sent_ns),
                                         record=record))
            self._note("observation_sent", event_id=record["event_id"],
                       sequence=1, sent_ns=sent_ns)
        except OSError:
            return  # the receiver already refused the credentials
        while True:
            try:
                msg = self.peer.recv()
            except ProtocolError as exc:
                if exc.reason in {"unexpected_eof", "timeout"}:
                    return
                raise
            if msg["kind"] == protocol.DURABLE_ACK:
                raise ProducerError("child_error", "an unregistered peer was acknowledged")
            if msg["kind"] == protocol.NOT_STORED:
                return

    def _s_stale_epoch(self):
        """Schema-valid records that carry an epoch nobody registered."""
        self._send(self._record("source_ready", 1))
        self._send(self._record("source_sealed", 2, dropped=0))

    def _s_wrong_attempt(self):
        """Schema-valid records that carry an attempt nobody registered."""
        self._send(self._record("source_ready", 1))
        self._send(self._record("source_sealed", 2, dropped=0))

    def _s_oversized(self):
        """One frame whose declared length is beyond the bound."""
        body = b"x" * (protocol.MAX_FRAME_BYTES + 1)
        try:
            self.peer.send_probe(body)
        except OSError:
            return
        self._frames_beyond_bound()

    def _frames_beyond_bound(self):
        """Wait for the refusal instead of assuming it. Bounded."""
        try:
            while True:
                msg = self.peer.recv()
                if msg["kind"] in {protocol.DURABLE_ACK, protocol.NOT_STORED}:
                    return
        except ProtocolError as exc:
            if exc.reason in {"unexpected_eof", "timeout"}:
                return
            raise

    def _s_truncated(self):
        """A partial frame, then the peer closes."""
        record = self._record("source_ready", 1)
        sent_ns = monotonic_ns()
        self.frames += 1
        raw = protocol.encode(protocol.make(protocol.OBSERVATION,
                                            envelope=self._envelope(record, sent_ns),
                                            record=record))
        try:
            if self.transport.length_prefix:
                # The fallback declares a length it never fulfils.
                self.peer.send_probe(raw[: len(raw) // 2],
                                     declared=len(raw))
            else:
                # A datagram is atomic, so a partial frame is invalid JSON.
                self.peer.send_raw(raw[: len(raw) // 2])
        except OSError:
            return
        self.peer.close()
        self.peer = None

    def _s_duplicate_key(self):
        """One frame with a repeated JSON key."""
        record = self._record("source_ready", 1)
        sent_ns = monotonic_ns()
        self.frames += 1
        frame = protocol.make(protocol.OBSERVATION,
                              envelope=self._envelope(record, sent_ns), record=record)
        raw = protocol.encode(frame)
        # encode() sorts keys, so "version" is last: append a second one.
        raw = raw[:-1] + b',"version":1}'
        try:
            self.peer.send_raw(raw)
        except OSError:
            return
        self._frames_beyond_bound()

    def _s_unknown_version(self):
        """One frame with a protocol version this checkout does not carry."""
        record = self._record("source_ready", 1)
        sent_ns = monotonic_ns()
        self.frames += 1
        frame = protocol.make(protocol.OBSERVATION,
                              envelope=self._envelope(record, sent_ns), record=record)
        raw = protocol.encode({**frame, "version": protocol.PROTOCOL_VERSION + 1})
        try:
            self.peer.send_raw(raw)
        except OSError:
            return
        self._frames_beyond_bound()

    def _s_unexpected_eof(self):
        """Connect, send nothing, close."""
        self.peer.close()
        self.peer = None

    def _s_no_seal(self):
        """Two valid frames, then close without the final frame."""
        self._expect(self._send(self._record("source_ready", 1)), "acked")
        self._expect(self._send(self._record(
            "write_denied", 2, operation="openat", target_class="read_only_root",
            errno="EROFS", proof="syscall_exit")), "acked")
        self.peer.close()
        self.peer = None

    def _s_retry(self):
        """An injected storage failure, then an exact redelivery of one identity."""
        first = self._record("source_ready", 1)
        self._expect(self._send(first), "not_stored:save_failure")
        self._expect(self._send(first), "acked")  # same event_id, same body
        self._expect(self._send(self._record(
            "write_denied", 2, operation="openat", target_class="read_only_root",
            errno="EROFS", proof="syscall_exit")), "acked")
        self._expect(self._send(self._record("source_sealed", 3, dropped=0)), "acked")

    def _s_critical(self):
        """A bound critical fact under two correlated storage faults."""
        self._send(self._record("source_ready", 1))
        self._send(self._record("forbidden_privilege_granted", 2))
        self._expect(self._send(self._record("source_sealed", 3, dropped=0)), "acked")

    def _s_single_wait(self):
        """One frame, its acknowledgement, then wait to be stopped."""
        self._expect(self._send(self._record("source_ready", 1)), "acked")
        self._wait_stop()

    def _s_descriptor(self):
        """A frame that smuggles one ancillary descriptor."""
        record = self._record("source_ready", 1)
        sent_ns = monotonic_ns()
        self.frames += 1
        frame = protocol.make(protocol.OBSERVATION,
                              envelope=self._envelope(record, sent_ns), record=record)
        raw = protocol.encode(frame)
        fd = os.open(self.run_dir / "descriptor-token", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            self.peer.send_with_descriptor(raw, fd)
        except OSError:
            return
        finally:
            os.close(fd)
        self._frames_beyond_bound()

    def _expect(self, answer, wanted):
        if answer != wanted:
            raise ProducerError("child_error", f"answer {answer!r} != {wanted!r}")

    # -- entry point -------------------------------------------------------
    def run(self):
        """One script, one exit code. Never raises into the supervisor."""
        reason = "stopped"
        try:
            self._connect_control()
            self.control.send(protocol.make(
                protocol.HELLO, role="producer", transport=self.transport.kind,
                pid=os.getpid()))
            self.registration = self._wait_start()
            self._build()
            declared = self.registration.get("declared_pid")
            if type(declared) is int and declared > 0:
                # Only the impostor script uses this: it declares the identity
                # of the registered producer while its kernel credentials stay
                # its own, which is exactly what the receiver must notice.
                self.declared_pid = declared
            if self.script != "silent":
                # One event connection per script, established here so no
                # script can forget it. The silent producer is the only one
                # that never connects, so a missing peer stays a refusal.
                self._connect_peer()
            getattr(self, "_s_" + self.script)()
        except ProducerError as exc:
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


# Every allowlisted script must exist, so a typo can not become a silent skip.
def missing_scripts():
    return tuple(sorted(name for name in scenarios.SCRIPTS
                        if not callable(getattr(SyntheticProducer, "_s_" + name,
                                                None))))


def main(argv):
    """Child entry point: a private run directory and one allowlisted script."""
    if len(argv) != 2:
        return 2
    run_dir, script = argv
    if script not in scenarios.SCRIPTS:
        # A case is resolved by name from the fixed table, never from input.
        return 2
    caps = transport.probe()
    try:
        chosen = transport.choose(caps)
    except transport.BlockedCapability:
        # A blocked capability is reported by the supervisor, not hidden here.
        return 3
    try:
        return SyntheticProducer(run_dir, script, chosen).run()
    except Exception:  # a child must never leave a traceback in the report
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
