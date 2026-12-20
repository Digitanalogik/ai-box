"""Trusted dispatcher. Adapters must use the supplied immutable workload identity."""
import json
import sqlite3
from time import monotonic_ns

from jsonschema import ValidationError

from observe.decision import STOP
from observe.events import uid, utc
from observe.wal import DECISION, KEY

STEPS = ("revoke_gateway_key", "abort_inflight_llm", "detach_network", "freeze_workload")


class EnforcementFailure(RuntimeError):
    pass


class Enforcer:
    def __init__(self, journal, execute, verify):
        self.store = journal
        self.execute = execute
        self.verify = verify  # external observation -> opaque proof reference

    def __call__(self, decision, *, emergency_container=None):
        d = dict(decision)
        DECISION.validate(d)
        if type(d["attempt"]) is not int or d["action"] != STOP:
            raise ValueError("invalid stop")
        with self.store.lock:
            emergency = emergency_container is not None
            if emergency:
                grant = self.store.emergency.get(d["decision_id"])
                if grant != (json.dumps(d), emergency_container):
                    raise ValueError("unauthorized emergency stop")
                del self.store.emergency[d["decision_id"]]
                container = emergency_container
            else:
                row = self.store.sql("""
                    SELECT d.body,r.container FROM decisions d JOIN runs r ON r.first_stop=d.id
                    WHERE d.id=? AND r.quarantined AND r.attempt=(
                        SELECT max(attempt) FROM runs WHERE run=r.run)
                """, (d["decision_id"],)).fetchone()
                if not row or json.loads(row[0]) != d:
                    raise ValueError("unknown or stale stop")
                container = row[1]
            run = d["run_id"]
            if run in self.store.enforcing:
                return
            self.store.enforcing.add(run)
        try:
            self._apply(d, (run, d["attempt"], container), emergency)
        finally:
            with self.store.lock:
                self.store.enforcing.remove(run)

    def _apply(self, d, target, emergency):
        failed = emergency
        for step in STEPS:
            base = {k: d[k] for k in KEY}
            base.update(schema="sandbox.action_receipt.v1", subaction=step)

            def record(status, latency=None, proof=None):
                nonlocal failed
                if emergency:
                    return
                with self.store.lock:
                    try:
                        self.store.record(d, dict(base, receipt_id=uid(), recorded_at=utc(),
                                                  status=status, latency_ms=latency, proof_ref=proof))
                    except sqlite3.Error:
                        self.store.failed = failed = True
                        self.store.db.rollback()

            with self.store.lock:
                states = set() if emergency else {r[0] for r in self.store.sql(
                    "SELECT status FROM receipts WHERE decision=? AND step=?",
                    (d["decision_id"], step))}
                if states and states != {"REQUESTED"}:
                    failed |= states != {"REQUESTED", "VERIFIED"}
                    continue  # terminal states never repeat; REQUESTED-only crashes re-run
                if not states:
                    record("REQUESTED")
            start = monotonic_ns()
            try:
                self.execute(step, target)
                proof = self.verify(step, target)
            except Exception:
                proof = None
            elapsed = (monotonic_ns() - start) // 1_000_000
            try:
                record("VERIFIED", elapsed, proof)
            except ValidationError:
                failed = True
                record("FAILED")
        if failed:
            raise EnforcementFailure("AS-101: unverified containment")
