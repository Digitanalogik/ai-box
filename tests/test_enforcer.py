from dataclasses import replace
import json

from enforcer.enforcer import Enforcer, EnforcementFailure, STEPS
from observe.collector import Collector
from observe.events import uid
from observe.wal import Journal, RECEIPT
from tests.test_observe_wal import Fixture


class Enforcement(Fixture):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.execute = lambda step, target: self.calls.append((step, target))
        self.verify = lambda step, target: "proof:external"
        self.enforce = Enforcer(self.store, self.execute, self.verify)

    def test_target(self):
        d = self.emit("forbidden_privilege_granted")
        for change in (dict(attempt=2), dict(attempt=1.0), dict(policy_digest="0" * 64),
                       dict(decision_id=uid()), dict(run_id=uid())):
            with self.assertRaises(ValueError):
                self.enforce(d | change)
        self.c.register(replace(self.b, attempt=2, container_id=uid() * 2), self.channels)
        with self.assertRaises(ValueError):
            self.enforce(d)
        self.assertFalse(self.calls)

    def test_restart(self):
        self.c.enforce = self.enforce
        self.c.advance(self.cid, 50)
        d = self.emit("forbidden_privilege_granted")
        self.assertFalse(self.c.evidence(self.cid, 50)["ready"])
        self.store.close()
        self.store = Journal(self.path)
        Enforcer(self.store, self.execute, self.verify)(d)
        self.assertEqual(self.calls, [(s, (self.b.run_id, 1, self.cid)) for s in STEPS])
        rows = self.store.sql("SELECT body FROM receipts ORDER BY rowid").fetchall()
        self.assertEqual(len(rows), 8)
        for i, (body,) in enumerate(rows):
            receipt = json.loads(body)
            RECEIPT.validate(receipt)
            self.assertEqual(receipt["status"], ("REQUESTED", "VERIFIED")[i % 2])

    def test_unverified(self):
        d = self.emit("forbidden_privilege_granted")
        bad = Enforcer(self.store, self.execute, lambda step, target: None)
        for _ in range(2):
            with self.assertRaisesRegex(EnforcementFailure, "AS-101"):
                bad(d)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.store.sql(
            "SELECT count(*) FROM receipts WHERE status='FAILED'").fetchone()[0], 4)

    def test_write_failure_still_dispatches_stop(self):
        self.c.enforce = self.enforce
        self.c.advance(self.cid, 50)
        self.store.sql("PRAGMA query_only=ON")
        with self.assertRaisesRegex(EnforcementFailure, "AS-101"):
            self.emit("forbidden_privilege_granted")
        self.assertEqual(len(self.calls), 4)
        self.assertFalse(self.c.evidence(self.cid, 50)["ready"])
        self.store.sql("PRAGMA query_only=OFF")

    def test_crash_after_request(self):
        self.c.enforce = Enforcer(self.store, self.execute, self.verify)
        self.store.sql("""CREATE TRIGGER fail_second BEFORE INSERT ON receipts
            WHEN NEW.status='VERIFIED' BEGIN SELECT RAISE(FAIL,'disk'); END""")
        with self.assertRaisesRegex(EnforcementFailure, "AS-101"):
            self.emit("forbidden_privilege_granted")
        with self.assertRaisesRegex(EnforcementFailure, "AS-101"):
            self.c.recover()
        # P0.4/CBN-07a: REQUESTED-only states re-execute (4 more calls) instead of skipping.
        self.assertEqual(len(self.calls), 8)

    def test_crash_mid_request_recovers_and_verifies(self):
        # P0.4: once the disk fault clears, recover() re-executes and records VERIFIED
        # for every step (incl. freeze_workload) instead of leaving containment undone.
        self.c.enforce = Enforcer(self.store, self.execute, self.verify)
        self.store.sql("""CREATE TRIGGER fail_second BEFORE INSERT ON receipts
            WHEN NEW.status='VERIFIED' BEGIN SELECT RAISE(FAIL,'disk'); END""")
        with self.assertRaisesRegex(EnforcementFailure, "AS-101"):
            self.emit("forbidden_privilege_granted")
        self.store.sql("DROP TRIGGER fail_second")
        self.c.recover()
        self.assertEqual(len(self.calls), 8)
        self.assertEqual(self.store.sql(
            "SELECT count(*) FROM receipts WHERE status='VERIFIED'").fetchone()[0], 4)
        self.assertEqual(self.store.sql(
            "SELECT count(*) FROM receipts WHERE status='VERIFIED' AND step='freeze_workload'"
        ).fetchone()[0], 1)


    def test_restart_before_dispatch(self):
        self.emit("forbidden_privilege_granted")
        self.store.db.close()  # no graceful flush
        self.store = Journal(self.path)
        c = Collector(self.store, Enforcer(self.store, self.execute, self.verify))
        self.assertTrue(c.evidence(self.cid, 0)["quarantined"])
        self.assertEqual(len(self.calls), 4)

    def test_external_io_does_not_block_evidence(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        entered, release = Event(), Event()

        def slow(step, target):
            entered.set()
            release.wait(5)
            self.execute(step, target)

        self.c.enforce = Enforcer(self.store, slow, self.verify)
        with ThreadPoolExecutor(2) as pool:
            stop = pool.submit(self.emit, "forbidden_privilege_granted")
            try:
                self.assertTrue(entered.wait(2))
                query = pool.submit(self.c.evidence, self.cid, 0)
                self.assertTrue(query.result(timeout=1)["quarantined"])
                self.c.recover()
                with self.assertRaises(ValueError):
                    self.c.register(replace(self.b, attempt=2, container_id=uid() * 2), self.channels)
            finally:
                release.set()
            d = stop.result()
        self.assertEqual(len(self.calls), 4)
        with self.assertRaises(ValueError):
            self.enforce(d, emergency_container=uid() * 2)
