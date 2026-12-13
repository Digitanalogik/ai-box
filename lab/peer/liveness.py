"""The persistent HostGate owner of the liveness stage (Q3 commit 2).

One explicit owner at a time, bound to one version-2 state directory that is
provisioned once and reopened under exclusive ownership afterwards. The owner
is a separate process, so its death is observed rather than assumed: an owner
that ends without closing leaves its marker behind, the next owner reopens the
same directory, drains, keeps admission closed and leaves the residual rows of
the interrupted attempt where the durable queue put them.

The owner holds a core TrustedReceiver and the core Session bound to that
persistent gate. Nothing is copied or loosened, and reconciliation goes only
through the existing account() and resolve() checks with synthetic evidence.
A fresh directory is never used to clear an incident, and an old attempt stays
held after the host is healthy again.

The owner is driven by one request file in the private run directory and one
fixed verb from a small allowlist. There is no shell, no free text and no user
input, and every outcome below is either a measurement or an explicit refusal.
"""
import json
import errno
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path
from time import monotonic_ns

from jsonschema.exceptions import ValidationError

from controller.policy import digest
from observe.events import Binding, LocalSource
from observe.queue import SaveFailure
from observe.receiver import HostGate, TrustedReceiver

from lab.peer import identity
from lab.peer.identity import IdentityError, validate_binding

# The fixed verbs an owner process understands. Anything else is refused
# before anything is opened.
VERBS = frozenset({"own", "abandon", "compete"})
# An owner that ends without closing leaves its marker behind on purpose, so
# the next owner can see that the previous one did not finish.
ABANDON_EXIT = 7
# The exit code of an owner whose request could not be read or checked.
REFUSED_EXIT = 1
# The fixed synthetic events one owner ingests, in order. The count is the
# bound: a request naming more is refused instead of clipped.
OWNER_EVENTS = ("source_ready", "write_denied", "source_sealed")
MAX_RECORDS = len(OWNER_EVENTS)
# The fixed field allowlists of one owner request. A competitor carries only
# the identity fields: it is refused by the kernel's own lock and does nothing
# else, so it has no action to declare.
OWNER_FIELDS = frozenset({"verb", "provision", "binding", "source"})
OWNER_ACTION_FIELDS = frozenset({"records", "admit", "complete", "resolve",
                                 "evidence", "fresh_run_id", "fresh_request",
                                 "hold"})
# Names inside the private run directory.
STATE_DIRNAME = "host-state"
REQUEST_TEMPLATE = "owner-request-{index}.json"
RESULT_TEMPLATE = "owner-result-{index}.json"
QUEUE_NAME = "owner-queue.jsonl"
MAX_OWNERS = 4
# fd 0 of a held owner is the supervisor's socketpair end. One byte means
# "this owner holds the exclusive lock"; the close means "you may finish".
# The ordering of a competition is therefore the kernel's, not a timer's.
HOLD_READY = b"1"
# A fixed synthetic resolution evidence digest: the shape the core's resolve()
# asks for. It is not a secret and not a credential.
OWNER_EVIDENCE = digest("q3:owner:resolution-evidence".encode("utf-8"))
_ID32 = re.compile(r"^[a-f0-9]{32}$")
_ID64 = re.compile(r"^[a-f0-9]{64}$")
# Residual rows are read back through the core's own observational replay, so
# a damaged or unreadable segment is a missing measurement, never a zero.
RESIDUAL_ERRORS = (OSError, ValueError, KeyError, RecursionError, TypeError,
                   SaveFailure, ValidationError)


def check_request(data):
    """Validate one owner request against the fixed field allowlist.

    Every field is checked by type and by bound. A missing field is an error,
    never an implicit default, and a competitor may not provision a directory.
    """
    if type(data) is not dict:
        raise IdentityError("owner request")
    verb = data.get("verb")
    if verb not in VERBS:
        raise IdentityError("owner verb")
    action = verb != "compete"
    fields = OWNER_FIELDS | OWNER_ACTION_FIELDS if action else OWNER_FIELDS
    if set(data) != fields:
        raise IdentityError("owner request fields")
    if type(data["provision"]) is not bool:
        raise IdentityError("owner provision")
    if verb == "compete" and data["provision"] is not False:
        raise IdentityError("a competitor never provisions")
    if data["source"] not in identity.SOURCES:
        raise IdentityError("owner source")
    binding = validate_binding(data["binding"])
    checked = {"verb": verb, "provision": data["provision"],
               "source": data["source"], "binding": asdict(binding)}
    if not action:
        return checked
    if type(data["records"]) is not int or not 0 <= data["records"] <= MAX_RECORDS:
        raise IdentityError("owner record count")
    for name in ("admit", "complete", "resolve", "fresh_request", "hold"):
        if type(data[name]) is not bool:
            raise IdentityError(f"owner {name}")
    if data["resolve"] and not data["complete"]:
        # Reopening admission needs every suspect accounted for first.
        raise IdentityError("resolve before account")
    evidence = data["evidence"]
    if data["resolve"]:
        if type(evidence) is not str or not _ID64.fullmatch(evidence):
            raise IdentityError("owner evidence")
    elif evidence is not None:
        raise IdentityError("evidence without a resolution")
    fresh = data["fresh_run_id"]
    if data["fresh_request"]:
        if type(fresh) is not str or not _ID32.fullmatch(fresh):
            raise IdentityError("owner fresh run id")
        if fresh == binding.run_id:
            raise IdentityError("a fresh control reuses the running attempt")
    elif fresh is not None:
        raise IdentityError("a fresh run id without a request")
    for name in ("records", "admit", "complete", "resolve", "evidence",
                 "fresh_run_id", "fresh_request", "hold"):
        checked[name] = data[name]
    return checked


class Owner:
    """One explicit owner of one version-2 state directory.

    The owner opens the persistent gate exclusively, admits or refuses the run
    the request names, ingests a bounded number of synthetic records into its
    own durable queue and reports what it measured. It never approves a
    release, never clears an incident it did not resolve, and never reuses a
    run ID or an attempt of a previous one.
    """

    def __init__(self, run_dir, request, *, index, clock=monotonic_ns):
        if type(index) is not int or not 0 <= index < MAX_OWNERS:
            raise IdentityError("owner index")
        self.request = check_request(request)
        self.binding = Binding(**self.request["binding"])
        self.index = index
        self.clock = clock
        self.run_dir = Path(run_dir)
        self.state_dir = self.run_dir / STATE_DIRNAME
        self.queue_path = self.run_dir / QUEUE_NAME
        self.result_path = self.run_dir / RESULT_TEMPLATE.format(index=index)
        # A new subscription epoch per owner, as the core's own source asks.
        self.source = LocalSource(self.binding, self.request["source"])
        self.gate = None
        self.receiver = None
        self.facts = {"index": index, "verb": self.request["verb"],
                      "provision": self.request["provision"],
                      "run_id": self.binding.run_id,
                      "attempt": self.binding.attempt,
                      "gate_opened": False, "admitted": None, "ingested": 0,
                      "accounted": None, "resolved": None, "drained": None,
                      "suspects": [], "affected": [], "refused": False,
                      "reason": None, "error": None, "residual_error": False,
                      "residual_rows": None, "residual_run_ids": [],
                      "fresh_admitted": None, "fresh_run_id": None,
                      "action": None}

    # -- one ownership step -------------------------------------------------
    def serve(self):
        """Run the requested step. Every outcome below is explicit."""
        try:
            if self.request["verb"] == "compete":
                self._compete()
            else:
                self._own()
        except OSError as exc:
            # The exclusive lock, a missing directory or a refused state: this
            # owner did not take ownership, and that is the measurement.
            self._refusal(exc)
        except (IdentityError, ValueError, RuntimeError) as exc:
            self._refusal(exc, "invalid_frame")
        finally:
            if self.request["verb"] != "abandon":
                # An abandoned owner must not remove the marker that tells the
                # next owner this one did not finish.
                self._close()
        self._write_result()
        if self.request["verb"] == "abandon":
            # The owner ends without closing on purpose: the marker and the
            # residual rows stay exactly where the durable queue put them.
            os._exit(ABANDON_EXIT)
        return self.facts

    def _refusal(self, exc, reason="registration_rejected"):
        self.facts["refused"] = True
        self.facts["reason"] = reason
        self.facts["error"] = type(exc).__name__

    def _compete(self):
        """A second owner: refused by the kernel's lock, or a contradiction."""
        try:
            self.gate = HostGate.open_state(self.state_dir, create=False)
        except BlockingIOError as exc:
            if exc.errno != errno.EWOULDBLOCK:
                raise
            # The first owner still holds the exclusive lock. Nothing else was
            # opened, read or written by this process.
            self.facts["refused"] = True
            self.facts["reason"] = "registration_rejected"
            self.facts["error"] = "owner_lock_held"
            return
        # Opening succeeded while another owner existed. That contradicts the
        # single-owner rule, so it is reported and the gate is released at once.
        self.facts["refused"] = False
        self.facts["reason"] = "registration_rejected"
        self.facts["error"] = "second_owner_acquired"
        self.gate.close()
        self.gate = None

    def _own(self):
        request = self.request
        self.gate = HostGate.open_state(self.state_dir,
                                        create=request["provision"])
        self.facts["gate_opened"] = True
        if not request["provision"]:
            # A reopening of existing state is the restart this stage measures.
            self.facts["reason"] = "restart"
        self.receiver = TrustedReceiver(
            self.binding, {request["source"]: self.source.epoch},
            self.queue_path, gate=self.gate, clock=self.clock)
        # Measured before admission: a reopening finds the residual rows of the
        # interrupted attempt, and the core marks the run that wrote them as
        # unfinished, which is what keeps admission closed.
        self._measure_residual()
        if request["admit"]:
            self.facts["admitted"] = self.gate.request(self.facts["run_id"])
        self.facts["drained"] = self.gate.drained
        self.facts["suspects"] = list(self.gate.suspects())
        if self.facts["admitted"]:
            self._ingest()
            if self.facts["ingested"]:
                result = self.receiver.seal(complete=True, verified=True,
                                            export_validated=True)
                self.facts["action"] = result.action
        if request["complete"]:
            self.facts["accounted"] = self.gate.account(self.facts["run_id"])
        if request["resolve"]:
            self.facts["resolved"] = self.gate.resolve(request["evidence"])
        self.facts["affected"] = self._affected()
        if request["fresh_request"]:
            self.facts["fresh_run_id"] = request["fresh_run_id"]
            self.facts["fresh_admitted"] = self.gate.request(
                request["fresh_run_id"])
        self._hold()

    # -- the measured part ---------------------------------------------------
    def _measure_residual(self):
        """What the durable queue still holds, measured by replay."""
        try:
            rows = 0
            run_ids = set()
            for item in self.receiver.queue.replay():
                rows += 1
                run_ids.add(item["run_id"])
        except RESIDUAL_ERRORS:
            # A damaged or unreadable segment is a missing measurement. The
            # rows are preserved, never repaired or rewritten here.
            self.facts["residual_error"] = True
            return
        self.facts["residual_rows"] = rows
        self.facts["residual_run_ids"] = sorted(run_ids)

    def _affected(self):
        """The runs this gate remembers as affected, by measurement."""
        known = set(self.facts["residual_run_ids"]) | {self.binding.run_id}
        return sorted(run_id for run_id in known if self.gate.was_affected(run_id))

    def _ingest(self):
        """A bounded number of synthetic records, each acknowledged durably."""
        for index in range(self.request["records"]):
            self.receiver.ingest(self.request["source"], self._record(index))
            self.facts["ingested"] += 1

    def _record(self, index):
        """One fixed synthetic event. No record content leaves this process."""
        event = OWNER_EVENTS[index]
        if event == "write_denied":
            return self.source.emit(event, operation="openat",
                                    target_class="read_only_root",
                                    errno="EROFS", proof="syscall_exit")
        if event == "source_sealed":
            return self.source.emit(event, dropped=0)
        return self.source.emit(event)

    def _hold(self):
        """Signal that this owner holds the lock, then wait for the release."""
        if not self.request["hold"] or self.gate is None:
            return
        os.write(0, HOLD_READY)
        while os.read(0, 1):
            pass

    def _close(self):
        """Release the durable queue and the exclusive owner."""
        if self.receiver is not None:
            self.receiver.close()
        if self.gate is not None:
            self.gate.close()

    def _write_result(self):
        """One bounded, durable result file. A short write is an error."""
        data = memoryview(json.dumps(self.facts, sort_keys=True).encode("utf-8"))
        fd = os.open(self.result_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC
                     | os.O_NOFOLLOW, 0o600)
        try:
            while data:
                written = os.write(fd, data)
                if written <= 0:
                    raise OSError("the result write made no progress")
                data = data[written:]
            os.fsync(fd)
        finally:
            os.close(fd)


def main(argv):
    """Owner process entry point: one private run directory and an index."""
    if len(argv) != 2:
        return REFUSED_EXIT
    run_dir = Path(argv[0])
    try:
        index = int(argv[1])
    except ValueError:
        return REFUSED_EXIT
    try:
        raw = (run_dir / REQUEST_TEMPLATE.format(index=index)).read_bytes()
        request = check_request(json.loads(raw))
    except (OSError, ValueError, IdentityError):
        # A request that can not be read or checked is refused, never guessed.
        return REFUSED_EXIT
    try:
        owner = Owner(run_dir, request, index=index)
    except (IdentityError, OSError, ValueError):
        return REFUSED_EXIT
    owner.serve()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
