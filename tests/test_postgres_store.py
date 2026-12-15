"""Set M41_TEST_DSN only for a disposable PostgreSQL database."""
import inspect
import os
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch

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

    def test_transaction_scope_and_parameters(self):
        driver = Mock()
        db = driver.connect.return_value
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
