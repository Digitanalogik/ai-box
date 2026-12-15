"""Stage 2 Store. Install psycopg 3 only on gateway replicas using PostgreSQL."""
import contextlib
import threading
from decimal import Decimal

from .store import SCHEMA, SQLiteStore


class _Row(dict):
    """The shared store queries use both column names and scalar row[0]."""

    def __getitem__(self, column):
        if column == 0:
            return next(iter(self.values()))
        return super().__getitem__(column)


def _rows(cursor):
    names = [col.name for col in cursor.description or ()]

    def build(values):
        # PostgreSQL SUM(bigint) returns numeric. Usage must stay JSON integers.
        return _Row((name, int(v) if isinstance(v, Decimal) else v)
                    for name, v in zip(names, values))

    return build


class _Connection:
    """Adapt only the fixed, parameterized SQL in store.py to psycopg."""

    def __init__(self, db):
        self.db = db
        self.lock = threading.RLock()

    def execute(self, sql, params=()):
        with self.lock:
            return self.db.execute(sql.replace("?", "%s"), params or None)


class PostgresStore(SQLiteStore):
    """Reuse the Store operations, replacing SQLite's connection and BEGIN IMMEDIATE.

    One connection per instance. Ordinary client cursors buffer results before
    releasing the instance lock. Serialize writers across replicas as in Stage 1,
    allowing concurrent readers. Use a dedicated gateway schema.
    """

    def __init__(self, dsn: str):
        import psycopg

        db = psycopg.connect(dsn, autocommit=True, row_factory=_rows, connect_timeout=5)
        self._pg = _Connection(db)
        try:
            db.execute("SET synchronous_commit = on")
            db.execute("SET default_transaction_isolation = 'read committed'")
            with db.transaction():
                # Concurrent replicas can bootstrap the same empty schema.
                db.execute("SELECT pg_advisory_xact_lock(410041)")
                db.execute(SCHEMA.replace("REAL", "DOUBLE PRECISION").replace("INTEGER", "BIGINT"))
        except BaseException:
            db.close()
            raise

    def _conn(self):
        return self._pg

    @contextlib.contextmanager
    def _tx(self):
        with self._pg.lock, self._pg.db.transaction():
            self._pg.execute("LOCK TABLE keys, calls IN SHARE ROW EXCLUSIVE MODE")
            yield self._pg

    def close(self) -> None:
        with self._pg.lock:
            self._pg.db.close()
