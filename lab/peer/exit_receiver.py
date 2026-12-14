"""The barrier receiver child of the Q3c exit probe.

This child is the lab's own receiver with one bounded change: before the real
append of its single pending write it enters a pre-append barrier. The barrier
notifies the supervisor with one BARRIER frame and then waits for an explicit
BARRIER_GO (permission to proceed) or a STOP_REQUEST (cancellation). The
enter/return observation around the actual append uses the same wrapper
pattern as the existing lab stall: the real append is saved once and the
queue's append is replaced for this child only.

Barrier, append, durability and seal stay distinct measurements: the barrier
is the hold before the write, the append return is the real write returning,
durability is the receiver's committed count and STORED notice, and the seal
is the binding final decision. No core callback is added; the core's append
exception path (SaveFailure) carries the cancellation, so a cancelled write
leaves no row and no acknowledgement.

Synthetic data only: no privileges, no network, no real credentials.
"""
import os
import sys
from pathlib import Path
from time import monotonic_ns

from observe.queue import SaveFailure

from lab.peer import protocol, transport
from lab.peer.identity import IdentityError
from lab.peer.protocol import ProtocolError
from lab.peer.receiver import (CONTROL_TIMEOUT_S, PeerReceiver, _blocked,
                               _exit_fields, _refuse, _wait_registration)
from lab.peer.transport import Channel

# The receiver-side bound of the barrier wait. The supervisor's liveness
# deadline and exit watch are shorter; whichever fires first ends the attempt
# explicitly instead of waiting silently.
BARRIER_WAIT_NS = 8 * 10**9
# The barrier is tied to the one granted observation of this child.
BARRIER_SEQUENCE = 1


class BarrierReceiver(PeerReceiver):
    """One receiver whose single pending write waits at a pre-append barrier."""

    def __init__(self, listening, registration, *, barrier_wait_ns=BARRIER_WAIT_NS,
                 **kwargs):
        if type(barrier_wait_ns) is not int or not 0 < barrier_wait_ns <= 60 * 10**9:
            raise ProtocolError("invalid_frame", "barrier wait bound")
        self.barrier_wait_ns = barrier_wait_ns
        self.barrier_entered_ns = None
        self.barrier_resolved_ns = None
        self.append_returned_ns = None
        self.barrier_action = None
        super().__init__(listening, registration, **kwargs)

    def _install_stall(self):
        """Install the barrier wrapper around the real append (lab pattern).

        The wrapper observes entry, notifies the supervisor once, waits for
        the explicit decision, then either cancels through the core's own
        SaveFailure path (no row, no acknowledgement) or runs the saved real
        append once and observes its return.
        """
        receiver = self

        def barrier(record):
            receiver.barrier_entered_ns = receiver.clock()
            receiver.barrier_action = None
            try:
                receiver._send_control(protocol.make(
                    protocol.BARRIER, barrier_ns=receiver.barrier_entered_ns))
            except (ProtocolError, OSError):
                pass  # a supervisor that went away is caught by its own deadline
            action = receiver._await_barrier()
            receiver.barrier_action = action
            receiver.barrier_resolved_ns = receiver.clock()
            if action == "cancel":
                # Cancellation travels the core's own append failure path: the
                # write never happens, so there is no row and no acknowledgement.
                raise SaveFailure("cancelled by the supervisor before the append")
            result = receiver._real_append(record)
            receiver.append_returned_ns = receiver.clock()
            try:
                receiver._send_control(protocol.make(
                    protocol.APPEND_RETURN, sequence=BARRIER_SEQUENCE,
                    append_ns=receiver.append_returned_ns,
                    resolve_ns=receiver.barrier_resolved_ns))
            except (ProtocolError, OSError):
                pass
            return result

        receiver._real_append = receiver.receiver.queue.append
        receiver.receiver.queue.append = barrier

    def _await_barrier(self):
        """Wait for the explicit continue or cancellation. Bounded, never silent."""
        deadline = monotonic_ns() + self.barrier_wait_ns
        while True:
            try:
                msg = self.control.recv_until(deadline)
            except ProtocolError as exc:
                if exc.reason == "timeout":
                    raise ProtocolError("timeout",
                                        "no barrier decision in the bound") from exc
                raise
            if msg["kind"] == protocol.BARRIER_GO:
                if msg["sequence"] != BARRIER_SEQUENCE:
                    raise ProtocolError("invalid_frame", "barrier go sequence")
                return "go"
            if msg["kind"] == protocol.STOP_REQUEST:
                return "cancel"
            raise ProtocolError("invalid_frame", f"unexpected {msg['kind']}")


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
        listening = transport.listen(run_dir / "peer.sock", chosen)
        control.send(protocol.make(protocol.READY, transport=chosen.kind,
                                   socket=str(run_dir / "peer.sock"),
                                   receiver_ns=monotonic_ns()))
        registration = _wait_registration(control)
        receiver = BarrierReceiver(listening, registration, transport_choice=chosen,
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))