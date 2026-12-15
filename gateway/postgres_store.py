"""Stage 2 Store. Install psycopg 3 only on gateway replicas using PostgreSQL."""
import contextlib
import threading
import weakref
from decimal import Decimal

from .store import SCHEMA, SQLiteStore


class _Row(dict):
    """The shared store queries use both column names and scalar row[0]."""

    def __getitem__(self, column):
        if type(column) is int and column == 0:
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
        # The thread-local reference disappears when its worker exits.
        self.close = weakref.finalize(self, db.close)

    def execute(self, sql, params=()):
        return self.db.execute(sql.replace("?", "%s"), params or None)


class PostgresStore(SQLiteStore):
    """Reuse the Store operations, replacing SQLite's connection and BEGIN IMMEDIATE.

    Each thread owns its connection. Only writers serialize across replicas.
    Use a dedicated gateway schema.
    """

    def __init__(self, dsn: str):
        import psycopg

        self._connect = psycopg.connect
        self._dsn = dsn
        self._local = threading.local()
        self._conns = weakref.WeakSet()
        self._conns_lock = threading.Lock()
        self._closed = False
        try:
            db = self._conn().db
            with db.transaction():
                # Concurrent replicas can bootstrap the same empty schema.
                db.execute("SELECT pg_advisory_xact_lock(410041)")
                db.execute(SCHEMA.replace("REAL", "DOUBLE PRECISION").replace("INTEGER", "BIGINT"))
        except BaseException:
            self.close()
            raise

    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if self._closed:
            raise RuntimeError("store is closed")
        if conn is not None:
            if not conn.db.closed and not conn.db.broken:
                return conn
            conn.close()
            del self._local.conn

        # No shared lock during network I/O, including connection setup.
        db = self._connect(self._dsn, autocommit=True, row_factory=_rows, connect_timeout=5)
        conn = _Connection(db)
        try:
            db.execute("SET lock_timeout = '5000ms'")
            db.execute("SET statement_timeout = '15000ms'")
            db.execute("SET idle_in_transaction_session_timeout = '30000ms'")
            db.execute("SET synchronous_commit = on")
            db.execute("SET default_transaction_isolation = 'read committed'")
            with self._conns_lock:
                if self._closed:
                    raise RuntimeError("store is closed")
                self._conns.add(conn)
                self._local.conn = conn
            return conn
        except BaseException:
            conn.close()
            raise

    @contextlib.contextmanager
    def _tx(self):
        conn = self._conn()
        with conn.db.transaction():
            conn.execute("LOCK TABLE keys, calls IN SHARE ROW EXCLUSIVE MODE")
            yield conn

    def close(self) -> None:
        with self._conns_lock:
            self._closed = True
            connections = list(self._conns)
            self._conns.clear()
        for conn in connections:
            conn.close()
