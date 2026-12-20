"""Set M41_TEST_DSN only for a disposable PostgreSQL database."""
import inspect
import os
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import MagicMock, Mock, call, patch

from gateway.postgres_store import PostgresStore, _rows
from gateway.store import Refused, Store


class PostgresTests(unittest.TestCase):
    def test_api(self):
        for name, operation in vars(Store).items():
            if not name.startswith("_"):
                self.assertEqual(inspect.signature(operation), inspect.signature(getattr(PostgresStore, name)))

    def test_rows(self):
        column = Mock()
        column.name = "used"
        row = _rows(Mock(description=[column]))((Decimal(77),))
        self.assertIs(type(row["used"]), int)
        self.assertEqual(row[0], 77)
        for column in (False, 0.0):
            with self.assertRaises(KeyError):
                row[column]

    def test_connections_and_timeouts(self):
        driver = Mock()
        dbs = [MagicMock(closed=False, broken=False) for _ in range(3)]
        driver.connect.side_effect = dbs
        with patch.dict("sys.modules", psycopg=driver):
            store = PostgresStore("unused")
        self.addCleanup(store.close)
        self.assertIs(store._conn().db, dbs[0])
        dbs[0].closed = True
        self.assertIs(store._conn().db, dbs[1])
        dbs[1].broken = True
        self.assertIs(store._conn().db, dbs[2])
        store.close()
        for db in dbs:
            db.execute.assert_has_calls([
                call("SET lock_timeout = '5000ms'"),
                call("SET statement_timeout = '15000ms'"),
                call("SET idle_in_transaction_session_timeout = '30000ms'")])
            db.close.assert_called_once()
        with self.assertRaises(RuntimeError):
            store._conn()

    def test_revocation_read_during_blocked_writer(self):
        blocked, release = threading.Event(), threading.Event()

        def execute(sql, params=None):
            if sql.startswith("LOCK TABLE"):
                blocked.set()
                if not release.wait(3):
                    raise TimeoutError
            return Mock(rowcount=1)

        driver = Mock()
        main, writer, reader = [MagicMock(closed=False, broken=False) for _ in range(3)]
        writer.execute.side_effect = execute
        reader.execute.return_value.fetchall.return_value = [("revoked",)]
        driver.connect.side_effect = [main, writer, reader]
        with patch.dict("sys.modules", psycopg=driver):
            store = PostgresStore("unused")
        self.addCleanup(store.close)
        with ThreadPoolExecutor(2) as pool:
            write = pool.submit(store.sweep, "replica")
            try:
                self.assertTrue(blocked.wait(1))
                read = pool.submit(store.revoked_among, ["revoked"])
                self.assertEqual(read.result(timeout=1), {"revoked"})
                self.assertFalse(write.done())
                self.assertIn("SELECT key FROM keys", reader.execute.call_args.args[0])
            finally:
                release.set()
            self.assertEqual(write.result(), 1)
            store.close()
            for db in (main, writer, reader):
                db.close.assert_called_once()

    def test_transaction_scope_and_parameters(self):
        driver = Mock()
        db = driver.connect.return_value
        db.closed = db.broken = False
        db.transaction.return_value = MagicMock()
        with patch.dict("sys.modules", psycopg=driver):
            store = PostgresStore("unused")
        db.reset_mock()
        db.execute.return_value.fetchone.return_value = None
        with self.assertRaises(Refused):
            store.reserve({"key": "opaque"}, "call", 1, 0, max_inflight=1, replica="r")
        lock, lookup = db.execute.call_args_list
        self.assertIn("LOCK TABLE keys, calls IN SHARE ROW EXCLUSIVE MODE", lock.args[0])
        self.assertIn("key=%s", lookup.args[0])
        self.assertEqual(lookup.args[1], ("opaque",))
        self.assertIs(db.transaction.return_value.__exit__.call_args.args[0], Refused)
        with self.assertRaises(Refused):
            store.reserve({}, "call", True, 0, max_inflight=1, replica="r")
        db.transaction.assert_called_once()

    @unittest.skipUnless(os.getenv("M41_TEST_DSN"), "requires disposable PostgreSQL")
    def test_two_replicas(self):
        a, b = [PostgresStore(os.environ["M41_TEST_DSN"]) for _ in range(2)]
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        sid = uuid.uuid4().hex
        key = a.issue_key(sandbox_id=sid, task_id="t", data_class="internal",
                          budget_tokens=10, models=["local"], rpm=10)
        row = b.get_key(key)
        self.assertEqual(row["models"], ["local"])

        def reserve(store):
            call = uuid.uuid4().hex
            try:
                store.reserve(row, call, 7, time.time(), max_inflight=2, replica=sid)
                return call
            except Refused as exc:
                self.assertEqual(exc.code, "budget_exhausted")
                return None

        with ThreadPoolExecutor(2) as pool:
            calls = list(pool.map(reserve, [a, b]))
        self.assertEqual(calls.count(None), 1)
        call = next(filter(None, calls))
        self.assertEqual(a.usage(key)["open"], 7)
        self.assertEqual(b.sweep(sid), 1)
        self.assertEqual(a.finish(call, "released"), 0)
        self.assertEqual(a.usage(key)["used"], 7)
        self.assertEqual(b.reconcile(call, 2), 1)
        self.assertEqual(a.usage(key)["used"], 2)
        self.assertEqual(a.list_calls(sid)[0]["state"], "settled")
        self.assertNotIn("key", a.list_keys()[0])
        self.assertEqual(a.revoke_sandbox(sid, "stop"), 1)
        self.assertEqual(b.revoked_among([key]), {key})
        with self.assertRaises(Refused) as refused:
            b.reserve(row, sid, 1, time.time(), max_inflight=2, replica=sid)
        self.assertEqual(refused.exception.code, "key_revoked")
