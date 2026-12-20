"""Typed HOLD evaluation, one-time digest-bound approval, terminal states (M1.3).

A held export can be released by a person - for exactly the bytes they reviewed.
telemetry_gap and attestation_fail never take a manual override (recovery is
attempt + 1); unclear_target goes to operator triage; policy_violation keeps
forensics and closes the attempt. Only risk_change and READY_FOR_REVIEW are
approvable, bound to (task_id, input_sha256, output_sha256), re-hashed at approval
time, and released exactly once. Persistence is an append-only JSONL log guarded
by flock; terminal states are RELEASED, REJECTED and EXPIRED (TTL).
"""
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
import re
import time

from export.packager import sha256_file

HOLD = "HOLD"
READY = "READY_FOR_REVIEW"
PENDING = "PENDING"
RELEASED = "RELEASED"
REJECTED = "REJECTED"
EXPIRED = "EXPIRED"

# hold_category values of contracts/decision.schema.json (sandbox.decision.v1).
CATEGORIES = ("none", "telemetry_gap", "unclear_target", "risk_change",
              "attestation_fail", "policy_violation")
APPROVABLE = frozenset({"risk_change", "none"})    # "none" == READY_FOR_REVIEW
TASK_ID_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SHA_RX = re.compile(r"[a-f0-9]{64}")


@dataclass(frozen=True)
class RunInputs:
    """Everything the gate sees about one finished run (trusted platform inputs)."""
    task_id: str
    input_sha256: str
    attestation: str = "passed"
    exit_code: int = 0
    telemetry_complete: bool = True
    quarantined: bool = False
    high_alerts: tuple = ()
    diff_findings: tuple = ()
    pack_problems: tuple = ()
    output_sha256: str | None = None


@dataclass(frozen=True)
class Verdict:
    action: str          # HOLD | READY_FOR_REVIEW
    hold_category: str   # CATEGORIES member
    reasons: tuple
    recovery: str        # manual_approval | new_attempt | operator_triage | close_attempt


@dataclass(frozen=True)
class Outcome:
    ok: bool
    reason: str = ""
    state: str | None = None
    recovery: str | None = None


def evaluate(inputs):
    """Map run inputs to a typed verdict.

    Priority: identity > policy_violation > attestation_fail > telemetry_gap >
    risk_change > READY_FOR_REVIEW. A failed run, a quarantine, a high alert or an
    export-gate rejection can never be released by hand (close_attempt); missing
    isolation or evidence can never be released by hand (new_attempt); only a
    digest-bound risk_change / READY_FOR_REVIEW takes a human approval.
    """
    if (not TASK_ID_RX.fullmatch(inputs.task_id or "")
            or not SHA_RX.fullmatch(inputs.input_sha256 or "")):
        return Verdict(HOLD, "unclear_target", ("identity_incomplete",), "operator_triage")
    reasons = []
    if inputs.quarantined:
        reasons.append("quarantined")
    if inputs.high_alerts:
        reasons.append("high_alerts")
    if type(inputs.exit_code) is not int or inputs.exit_code != 0:
        reasons.append(f"exit_code:{inputs.exit_code}")
    if inputs.pack_problems:
        reasons += [f"export_check:{p.kind}:{p.path}" for p in inputs.pack_problems]
    if reasons:
        return Verdict(HOLD, "policy_violation", tuple(sorted(set(reasons))), "close_attempt")
    if inputs.attestation != "passed":
        return Verdict(HOLD, "attestation_fail", ("isolation_not_verified",), "new_attempt")
    if inputs.telemetry_complete is not True:
        return Verdict(HOLD, "telemetry_gap", ("evidence_incomplete",), "new_attempt")
    if not SHA_RX.fullmatch(inputs.output_sha256 or ""):
        return Verdict(HOLD, "unclear_target", ("artifact_unidentified",), "operator_triage")
    if inputs.diff_findings:
        return Verdict(HOLD, "risk_change",
                       tuple(sorted(f"{f['risk']}:{f['path']}" for f in inputs.diff_findings)),
                       "manual_approval")
    return Verdict(READY, "none", (), "manual_approval")


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".%03dZ" % (int(epoch * 1000) % 1000)


def _states(rows, now, ttl):
    """Effective state per task -> (terminal, pending, computed_expired).

    Recorded RELEASED/REJECTED are absolute: computed TTL expiry never overrides a
    terminal state (EXP-2). A task is EXPIRED only when every pending row for it is
    past TTL, so an expired old attempt never expires a newer still-valid pending
    attempt; re-registering after EXPIRED revives the task as a new attempt.
    computed_expired lists tasks whose EXPIRED is not yet persisted (EXP-2).
    """
    live, stale, recorded = {}, {}, {}
    for row in rows:
        task = row["task_id"]
        state = row["state"]
        if state == PENDING:
            if now - row["epoch"] > ttl:
                stale.setdefault(task, []).append(row)
            else:
                live.setdefault(task, []).append(row)
        else:
            recorded[task] = state
    terminal, pending, computed = {}, {}, set()
    for task in set(live) | set(stale) | set(recorded):
        recorded_state = recorded.get(task)
        if recorded_state in (RELEASED, REJECTED):
            terminal[task] = recorded_state          # absolute: never overridden
        elif task in live:
            pending[task] = live[task]   # stale attempts must never match (EXP-2b)
        elif recorded_state == EXPIRED:
            terminal[task] = EXPIRED                 # already persisted
        else:
            terminal[task] = EXPIRED                 # computed: every row stale
            computed.add(task)
    return terminal, pending, computed


class ApprovalRegistry:
    """flock-protected append-only JSONL registry of hold/approval decisions."""

    def __init__(self, path, *, ttl_seconds=86400, clock=time.time):
        if type(ttl_seconds) is not int or ttl_seconds < 1:
            raise ValueError("invalid ttl")
        if not callable(clock):
            raise ValueError("invalid clock")
        self.path = path
        self.ttl_seconds = ttl_seconds
        self.clock = clock

    @contextmanager
    def _locked(self):
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield fd
        finally:
            os.close(fd)   # closing releases the flock

    @staticmethod
    def _read(fd):
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            chunks.append(chunk)
        rows = []
        for line in b"".join(chunks).split(b"\n"):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                raise ValueError("registry corrupt") from None
        return rows

    @staticmethod
    def _append(fd, row):
        payload = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        os.lseek(fd, 0, os.SEEK_END)
        written = 0
        while written < len(payload):
            written += os.write(fd, payload[written:])
        os.fsync(fd)

    def _row(self, task, state, now, *, by, input_sha256=None, output_sha256=None,
             hold_category="none", reasons=(), recovery=None):
        return {"ts": _iso(now), "epoch": now, "task_id": task, "input_sha256": input_sha256,
                "output_sha256": output_sha256, "state": state, "hold_category": hold_category,
                "reasons": list(reasons), "recovery": recovery, "by": by}

    def _expire_pass(self, fd, rows, now):
        """Persist TTL transitions so EXPIRED is durable, not just computed."""
        terminal, pending, computed = _states(rows, now, self.ttl_seconds)
        expired = []
        for task in sorted(computed):
            self._append(fd, self._row(task, EXPIRED, now, by=None))
            expired.append(task)
        return terminal, pending, expired

    def register(self, inputs, verdict):
        """Record one evaluated run as PENDING, bound to its exact digests."""
        if not TASK_ID_RX.fullmatch(inputs.task_id or ""):
            raise ValueError("invalid task_id")
        if not SHA_RX.fullmatch(inputs.input_sha256 or ""):
            raise ValueError("invalid input digest")
        if inputs.output_sha256 is not None and not SHA_RX.fullmatch(inputs.output_sha256):
            raise ValueError("invalid output digest")
        if verdict.action not in (HOLD, READY) or verdict.hold_category not in CATEGORIES:
            raise ValueError("invalid verdict")
        if (verdict.action == READY) != (verdict.hold_category == "none"):
            raise ValueError("verdict/action mismatch")
        with self._locked() as fd:
            terminal, _, _ = _states(self._read(fd), self.clock(), self.ttl_seconds)
            if terminal.get(inputs.task_id) in (RELEASED, REJECTED):
                state = terminal[inputs.task_id]
                return Outcome(False, f"task_{state.lower()}", state=state)
            self._append(fd, self._row(inputs.task_id, PENDING, self.clock(), by=None,
                                       input_sha256=inputs.input_sha256,
                                       output_sha256=inputs.output_sha256,
                                       hold_category=verdict.hold_category,
                                       reasons=verdict.reasons, recovery=verdict.recovery))
        return Outcome(True, "registered", state=PENDING, recovery=verdict.recovery)

    def approve(self, task_id, input_sha256, output_sha256, artifact_path, approved_by, now=None):
        """Release one held export for exactly the bytes a person reviewed - once."""
        if not approved_by or not isinstance(approved_by, str):
            raise ValueError("invalid approver")
        if not SHA_RX.fullmatch(input_sha256 or ""):
            raise ValueError("invalid digest")
        # output_sha256=None matches an entry whose artifact was never identified;
        # such entries are never approvable, so the category check stays reachable.
        if output_sha256 is not None and not SHA_RX.fullmatch(output_sha256):
            raise ValueError("invalid digest")
        now = self.clock() if now is None else now
        with self._locked() as fd:
            terminal, pending, _ = self._expire_pass(fd, self._read(fd), now)
            if terminal.get(task_id) == RELEASED:
                return Outcome(False, "task_already_released", state=RELEASED)
            if task_id in terminal:
                return Outcome(False, f"task_{terminal[task_id].lower()}", state=terminal[task_id])
            held = pending.get(task_id, [])
            match = next((r for r in held if r["input_sha256"] == input_sha256
                          and r["output_sha256"] == output_sha256), None)
            if match is None:
                return Outcome(False, "no_held_export_with_these_hashes",
                               state=PENDING if held else None)
            if match["hold_category"] not in APPROVABLE:
                return Outcome(False, "manual_approval_forbidden", state=PENDING,
                               recovery=match["recovery"])
            try:
                actual = sha256_file(artifact_path)
            except OSError:
                return Outcome(False, "artifact_changed_since_review", state=PENDING)
            if actual != output_sha256:
                return Outcome(False, "artifact_changed_since_review", state=PENDING)
            self._append(fd, self._row(task_id, RELEASED, now, by=approved_by,
                                       input_sha256=input_sha256, output_sha256=output_sha256,
                                       hold_category=match["hold_category"],
                                       reasons=match["reasons"], recovery=match["recovery"]))
            return Outcome(True, "approved", state=RELEASED, recovery="manual_approval")

    def reject(self, task_id, reason, approved_by, now=None):
        """Close a held export as REJECTED (terminal, with reason)."""
        if not reason or not isinstance(reason, str):
            raise ValueError("invalid reason")
        if not approved_by or not isinstance(approved_by, str):
            raise ValueError("invalid approver")
        now = self.clock() if now is None else now
        with self._locked() as fd:
            terminal, pending, _ = self._expire_pass(fd, self._read(fd), now)
            if terminal.get(task_id) == RELEASED:
                return Outcome(False, "task_already_released", state=RELEASED)
            if task_id in terminal:
                return Outcome(False, f"task_{terminal[task_id].lower()}", state=terminal[task_id])
            if task_id not in pending:
                return Outcome(False, "not_pending")
            self._append(fd, self._row(task_id, REJECTED, now, by=approved_by,
                                       reasons=(reason,)))
            return Outcome(True, "rejected", state=REJECTED)

    def expire_stale(self, now=None):
        """Mark every pending task past TTL as EXPIRED (terminal); returns task ids."""
        now = self.clock() if now is None else now
        with self._locked() as fd:
            _, _, expired = self._expire_pass(fd, self._read(fd), now)
        return expired

    def state_of(self, task_id, now=None):
        """RELEASED / REJECTED / EXPIRED / PENDING / None for one task (read-only view)."""
        now = self.clock() if now is None else now
        with self._locked() as fd:
            terminal, pending, _ = _states(self._read(fd), now, self.ttl_seconds)
        if task_id in terminal:
            return terminal[task_id]
        return PENDING if task_id in pending else None