"""Synthetic fixed worker child of the exit probe (Q3c task 1.7 follow-up).

The worker is a new child process with one fixed script resolved by name; it
reads no command line work input and touches no host state. Its purpose is the
independent side of the exit evidence: it presents one granted observation,
exchanges the control-channel grant lifecycle, reports its own quiescence and
then ends in one of two measured ways - exit on its own, or stay alive until
the supervisor's explicit cleanup stop - so the supervisor can compare an
observed exit against a still-alive worker over the same report.

A claim is a claim: the contradictory-report script reports one more completed
observation than the acknowledgements it ever received, and the evaluator must
catch the contradiction instead of believing it. Every read is bounded by an
absolute deadline and every acknowledgement is verified against the record it
answers, exactly like the base worker's. A missing answer is a measured child
error with a fixed reason, never a silent success.

Synthetic data only: no privileges, no network, no real credentials.
"""
import select
import sys
from pathlib import Path
from time import monotonic_ns

from lab.peer import protocol, transport
from lab.peer.worker import FixedWorker, WorkerError

# The fixed scripts this probe adds. They are fixed frame sequences, never
# inputs: like the base worker's table, an unlisted name is refused. The
# delegated scripts (single_then_wait, critical_sequence, wrong_attempt) are
# resolved from the base class and are not allowlisted here.
EXIT_WORKER_SCRIPTS = frozenset({
    "exit_after_report",   # report, then exit on its own (clean exit)
    "abort_after_report",  # report, then stay alive until the cleanup stop
    "false_report",        # report contradicts the measured acknowledgements
    "partial_frame",       # one half frame from the registered peer, then gone
})

# Bounds. The channel timeout caps one blocking read; the absolute budget caps
# the whole script, like the base worker's.
SCRIPT_BUDGET_S = 25.0
# The peer drain bound after the cleanup stop: a bounded wait for the answer
# of the cancelled write, so the worker never exits over an unread frame.
PEER_DRAIN_S = 1.0


class ExitWorker(FixedWorker):
    """Runs one exit-probe script over one event connection and one control."""

    def __init__(self, run_dir, script, chosen):
        if script not in EXIT_WORKER_SCRIPTS:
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

    # -- the report half of every granted script ---------------------------
    def _report_common(self, completed):
        """Grant, one observation, the denied next request, the self-report.

        The claim is whatever the caller passes: the honest scripts pass the
        acknowledgements they ever received, the contradictory one passes one
        more. The supervisor measures; this method only reports.
        """
        self._wait_grant()
        record = self._record("source_ready")
        self._send_only(record)
        self.control.send(protocol.make(protocol.WORK_REQUEST, sequence=2))
        denial = self._wait_denial()
        if denial["sequence"] != 2 or denial["reason"] != "withheld":
            raise WorkerError("invalid_frame", "unexpected denial")
        self.control.send(protocol.make(
            protocol.QUIESCENT, completed=completed, last_sequence=1,
            receiver_ns=monotonic_ns()))
        return record

    # -- scripts -----------------------------------------------------------
    def _drain_peer(self):
        """Read and discard any pending answer of the granted item, bounded.

        The refusal of the cancelled write may still be in flight when the
        cleanup stop arrives. A worker that exits over an unread frame invites
        a connection reset that the receiver would measure as a child error;
        draining keeps the peer's end an ordinary, measured EOF.
        """
        deadline = monotonic_ns() + int(PEER_DRAIN_S * 1e9)
        while monotonic_ns() < deadline:
            readable, _, _ = select.select([self.peer.fileno()], [], [], 0.05)
            if not readable:
                return
            try:
                self.peer.recv()
            except (protocol.ProtocolError, OSError):
                return

    def _s_exit_after_report(self):
        """One granted item, the report, then a clean exit on its own."""
        self._report_common(self.acks)
        return "stopped"

    def _s_abort_after_report(self):
        """The same report, then alive until the supervisor's cleanup stop.

        This is the control case: the worker does not exit after reporting,
        so the supervisor must cancel the held write and end this worker by
        its own retained handle.
        """
        self._report_common(self.acks)
        while True:
            msg = self._control_recv()
            if msg["kind"] == protocol.STOP_REQUEST:
                # The cleanup stop is an explicit end, not a failure: drain
                # the peer's pending answer, report it as the clean stop it
                # is and let the supervisor's handle retire this worker.
                self._drain_peer()
                return "stopped"
            raise WorkerError("invalid_frame", f"unexpected {msg['kind']}")

    def _s_false_report(self):
        """A report that contradicts the measured acknowledgements.

        completed is one more than this worker ever received. The contradiction
        is the measurement; the evaluator must flag it, never believe it.
        """
        self._report_common(self.acks + 1)
        return "stopped"

    def _s_partial_frame(self):
        """One half frame from the registered peer, then the connection ends.

        No grant is involved: the framing fault is refused before any write.
        The declared length on the stream fallback is the full frame, so the
        partial write is visible as an incomplete frame instead of a short one.
        """
        record = self._record("source_ready")
        raw = protocol.encode(protocol.make(protocol.OBSERVATION,
                                            envelope=self._envelope(record, 1),
                                            record=record))
        half = raw[: max(1, len(raw) // 2)]
        try:
            self.peer.send_probe(half, declared=len(raw))
        except OSError:
            return "stopped"
        self.peer.close()
        self.peer = None
        return "stopped"


def missing_scripts():
    """Every allowlisted script must exist, so a typo is never a silent skip."""
    return tuple(sorted(name for name in EXIT_WORKER_SCRIPTS
                        if not callable(getattr(ExitWorker, "_s_" + name, None))))


def main(argv):
    """Child entry point: a private run directory and one allowlisted script."""
    if len(argv) != 2:
        return 2
    run_dir, script = argv
    if script not in EXIT_WORKER_SCRIPTS:
        # A script is resolved by name from the fixed table, never from input.
        # The delegated scripts belong to the base worker, not this probe.
        return 2
    caps = transport.probe()
    try:
        chosen = transport.choose(caps)
    except transport.BlockedCapability:
        # A blocked capability is reported by the supervisor, not hidden here.
        return 3
    try:
        return ExitWorker(run_dir, script, chosen).run()
    except Exception:  # a child must never leave a traceback in the report
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))