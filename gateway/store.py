"""Pluggable transactional state store for the hardened LLM gateway (M1.1 / D15 / D36).

Defines a minimal `Store` protocol so Stage 1 runs on a local SQLite WAL file
(`SQLiteStore`, shared across replicas on one host with PRAGMA synchronous=FULL)
and Stage 2 Kubernetes swaps in `PostgresStore` with identical transaction semantics.
"""
import contextlib
import json
import os
import secrets
import sqlite3
import stat
import threading
import time
from typing import Protocol


class Refused(Exception):
    """Structured fail-closed refusal returned to the sandbox data plane."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


FINAL_STATES = frozenset({"settled", "released", "ambiguous", "cancelled"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS keys(
    key TEXT PRIMARY KEY,
    sandbox_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    data_class TEXT NOT NULL,
    budget INTEGER NOT NULL,
    models TEXT NOT NULL,
    rpm INTEGER NOT NULL,
    bind_ip TEXT,
    revoked TEXT,
    issued REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS keys_sid ON keys(sandbox_id);

CREATE TABLE IF NOT EXISTS calls(
    call_id TEXT PRIMARY KEY,
    key TEXT NOT NULL REFERENCES keys(key),
    replica TEXT NOT NULL,
    reserved INTEGER NOT NULL,
    actual INTEGER,
    state TEXT NOT NULL,
    started REAL NOT NULL,
    ended REAL
);
CREATE INDEX IF NOT EXISTS calls_key_state ON calls(key, state);
CREATE INDEX IF NOT EXISTS calls_key_started ON calls(key, started);
"""

CHARGED_SQL = """COALESCE(SUM(CASE state
    WHEN 'settled' THEN actual
    WHEN 'ambiguous' THEN reserved
    WHEN 'cancelled' THEN COALESCE(actual, reserved)
    ELSE 0 END), 0)"""


class Store(Protocol):
    """Shared transactional state interface across gateway replicas."""

    def issue_key(
        self,
        *,
        sandbox_id: str,
        task_id: str,
        data_class: str,
        budget_tokens: int,
        models: list[str],
        rpm: int,
        bind_ip: str | None = None,
        attempt: int = 1,
        key: str | None = None,
    ) -> str: ...

    def get_key(self, key: str) -> dict | None: ...

    def bind_ip(self, sandbox_id: str, ip: str) -> int: ...

    def revoke_sandbox(self, sandbox_id: str, reason: str) -> int: ...

    def is_revoked(self, key: str) -> bool: ...

    def revoked_among(self, keys: set[str] | list[str]) -> set[str]: ...

    def reserve(
        self,
        key_row: dict,
        call_id: str,
        amount: int,
        now: float,
        *,
        max_inflight: int,
        replica: str,
    ) -> None: ...

    def finish(self, call_id: str, state: str, actual: int | None = None) -> int: ...

    def reconcile(self, call_id: str, actual: int) -> int: ...

    def sweep(self, replica: str) -> int: ...

    def usage(self, key: str) -> dict: ...

    def list_keys(self) -> list[dict]: ...

    def list_calls(self, sandbox_id: str) -> list[dict]: ...

    def stats(self) -> dict: ...

    def close(self) -> None: ...


def _ensure_private_db(path: str) -> None:
    """Reject symlinks/special files at the DB path and enforce 0o600 permissions."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("gateway state store must be a regular file")
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


class _ThreadConn:
    """Owns one thread-local sqlite3.Connection and closes it deterministically on thread exit."""

    __slots__ = ("conn", "store", "closed")

    def __init__(self, conn: sqlite3.Connection, store: "SQLiteStore"):
        self.conn = conn
        self.store = store
        self.closed = False

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.store._discard_conn(self.conn)
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def __del__(self) -> None:
        self.close()


class SQLiteStore:
    """Single-host multi-replica transactional store backed by SQLite WAL (synchronous=FULL)."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        _ensure_private_db(self.path)
        self._local = threading.local()
        self._conns_lock = threading.Lock()
        self._conns: list[sqlite3.Connection] = []
        try:
            self._init_schema()
        except BaseException:
            self.close()
            raise

    def _init_schema(self) -> None:
        conn = self._conn()
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
        if not mode or str(mode[0]).lower() != "wal":
            raise RuntimeError("SQLite WAL mode unavailable")
        conn.execute("PRAGMA synchronous=FULL")
        conn.executescript(SCHEMA)

    def _discard_conn(self, conn: sqlite3.Connection) -> None:
        with self._conns_lock:
            try:
                self._conns.remove(conn)
            except ValueError:
                pass

    def _conn(self) -> sqlite3.Connection:
        holder = getattr(self._local, "holder", None)
        if holder is None or holder.closed:
            conn = sqlite3.connect(
                self.path,
                timeout=15.0,
                isolation_level=None,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute("PRAGMA foreign_keys=ON")
            holder = _ThreadConn(conn, self)
            self._local.holder = holder
            with self._conns_lock:
                self._conns.append(conn)
        return holder.conn

    @contextlib.contextmanager
    def _tx(self):
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def close(self) -> None:
        with self._conns_lock:
            conns, self._conns = self._conns, []
        holder = getattr(self._local, "holder", None)
        if holder is not None:
            holder.closed = True
            delattr(self._local, "holder")
        for conn in conns:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    def issue_key(
        self,
        *,
        sandbox_id: str,
        task_id: str,
        data_class: str,
        budget_tokens: int,
        models: list[str],
        rpm: int,
        bind_ip: str | None = None,
        attempt: int = 1,
        key: str | None = None,
    ) -> str:
        if not isinstance(sandbox_id, str) or not sandbox_id.strip():
            raise ValueError("sandbox_id must be a non-empty string")
        if type(attempt) is not int or attempt < 1:
            raise ValueError("attempt must be a positive integer")
        if type(budget_tokens) is not int or budget_tokens < 1:
            raise ValueError("budget_tokens must be a positive integer")
        if type(rpm) is not int or rpm < 1:
            raise ValueError("rpm must be a positive integer")
        if not isinstance(models, list) or not models or not all(isinstance(m, str) and m for m in models):
            raise ValueError("models must be a non-empty list of logical model names")
        if bind_ip is not None and (not isinstance(bind_ip, str) or not bind_ip.strip()):
            raise ValueError("bind_ip must be a non-empty string or None")
        token = key or ("sk-sbx-" + secrets.token_urlsafe(24))
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO keys(key, sandbox_id, task_id, attempt, data_class, budget, models, rpm, bind_ip, revoked, issued) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                (token, sandbox_id, task_id, attempt, data_class, budget_tokens,
                 json.dumps(models), rpm, bind_ip, time.time()),
            )
        return token

    def get_key(self, key: str) -> dict | None:
        row = self._conn().execute("SELECT * FROM keys WHERE key=?", (key,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["models"] = json.loads(data["models"])
        return data

    def bind_ip(self, sandbox_id: str, ip: str) -> int:
        if not isinstance(ip, str) or not ip.strip():
            raise ValueError("ip must be a non-empty string")
        with self._tx() as conn:
            return conn.execute(
                "UPDATE keys SET bind_ip=? WHERE sandbox_id=? AND revoked IS NULL",
                (ip.strip(), sandbox_id),
            ).rowcount

    def revoke_sandbox(self, sandbox_id: str, reason: str) -> int:
        why = str(reason or "revoked")[:200]
        with self._tx() as conn:
            updated = conn.execute(
                "UPDATE keys SET revoked=? WHERE sandbox_id=? AND revoked IS NULL",
                (why, sandbox_id),
            ).rowcount
            if updated:
                return updated
            return conn.execute(
                "SELECT COUNT(*) FROM keys WHERE sandbox_id=?", (sandbox_id,)
            ).fetchone()[0]

    def is_revoked(self, key: str) -> bool:
        row = self._conn().execute("SELECT revoked FROM keys WHERE key=?", (key,)).fetchone()
        return row is None or row["revoked"] is not None

    def revoked_among(self, keys: set[str] | list[str]) -> set[str]:
        unique = list(set(keys))
        if not unique:
            return set()
        placeholders = ",".join("?" * len(unique))
        rows = self._conn().execute(
            f"SELECT key FROM keys WHERE revoked IS NOT NULL AND key IN ({placeholders})",
            unique,
        ).fetchall()
        return {r[0] for r in rows}

    @staticmethod
    def _usage(conn: sqlite3.Connection, key: str) -> dict:
        row = conn.execute(
            f"SELECT {CHARGED_SQL} AS used, "
            "COALESCE(SUM(CASE WHEN state='reserved' THEN reserved ELSE 0 END), 0) AS open, "
            "COALESCE(SUM(CASE WHEN state='reserved' THEN 1 ELSE 0 END), 0) AS inflight, "
            "COALESCE(SUM(CASE WHEN state='settled' THEN 1 ELSE 0 END), 0) AS requests "
            "FROM calls WHERE key=?",
            (key,),
        ).fetchone()
        return dict(row)

    def usage(self, key: str) -> dict:
        return self._usage(self._conn(), key)

    def reserve(
        self,
        key_row: dict,
        call_id: str,
        amount: int,
        now: float,
        *,
        max_inflight: int,
        replica: str,
    ) -> None:
        if type(amount) is not int or amount <= 0:
            raise Refused(400, "invalid_budget", "token reservation must be a positive integer")
        if type(max_inflight) is not int or max_inflight < 1:
            raise ValueError("max_inflight must be >= 1")
        with self._tx() as conn:
            row = conn.execute(
                "SELECT revoked, budget, rpm FROM keys WHERE key=?",
                (key_row["key"],),
            ).fetchone()
            if row is None or row["revoked"] is not None:
                raise Refused(403, "key_revoked", "access revoked")
            recent = conn.execute(
                "SELECT COUNT(*) FROM calls WHERE key=? AND started>?",
                (key_row["key"], now - 60.0),
            ).fetchone()[0]
            if recent >= row["rpm"]:
                raise Refused(429, "rate_limited", "requests per minute exceeded")
            u = self._usage(conn, key_row["key"])
            if u["inflight"] >= max_inflight:
                raise Refused(429, "concurrency_limited", "too many requests in flight for this run")
            if u["used"] + u["open"] + amount > row["budget"]:
                raise Refused(429, "budget_exhausted", "token budget for this run is exhausted")
            conn.execute(
                "INSERT INTO calls(call_id, key, replica, reserved, actual, state, started, ended) "
                "VALUES(?, ?, ?, ?, NULL, 'reserved', ?, NULL)",
                (call_id, key_row["key"], replica, amount, now),
            )

    def finish(self, call_id: str, state: str, actual: int | None = None) -> int:
        """Idempotently close an open reservation. Repeated calls are no-ops."""
        if state not in FINAL_STATES:
            raise ValueError(f"invalid final call state: {state!r}")
        if state == "released":
            actual = 0
        elif state == "ambiguous":
            actual = None
        elif state == "settled":
            if type(actual) is not int or actual < 0:
                raise ValueError("settled call requires non-negative integer actual usage")
        elif actual is not None and (type(actual) is not int or actual < 0):
            raise ValueError("cancelled actual usage must be None or non-negative integer")
        with self._tx() as conn:
            return conn.execute(
                "UPDATE calls SET state=?, actual=?, ended=? WHERE call_id=? AND state='reserved'",
                (state, actual, time.time(), call_id),
            ).rowcount

    def reconcile(self, call_id: str, actual: int) -> int:
        """Settle a previously ambiguous or cancelled call from provider billing records."""
        if type(actual) is not int or actual < 0:
            raise ValueError("actual usage must be a non-negative integer")
        with self._tx() as conn:
            return conn.execute(
                "UPDATE calls SET state='settled', actual=?, ended=? "
                "WHERE call_id=? AND state IN ('ambiguous', 'cancelled')",
                (actual, time.time(), call_id),
            ).rowcount

    def sweep(self, replica: str) -> int:
        """Mark calls left open by a previous crashed incarnation of this replica as ambiguous."""
        with self._tx() as conn:
            return conn.execute(
                "UPDATE calls SET state='ambiguous', ended=? WHERE replica=? AND state='reserved'",
                (time.time(), replica),
            ).rowcount

    def list_keys(self) -> list[dict]:
        conn = self._conn()
        out = []
        for row in conn.execute("SELECT * FROM keys ORDER BY issued"):
            data = dict(row)
            raw_key = data.pop("key")
            u = self._usage(conn, raw_key)
            data.update(
                models=json.loads(data["models"]),
                budget_tokens=data.pop("budget"),
                used_tokens=u["used"],
                reserved_tokens=u["open"],
                inflight=u["inflight"],
                requests=u["requests"],
            )
            out.append(data)
        return out

    def list_calls(self, sandbox_id: str) -> list[dict]:
        rows = self._conn().execute(
            "SELECT calls.call_id, calls.replica, calls.reserved, calls.actual, calls.state, "
            "calls.started, calls.ended FROM calls JOIN keys USING(key) "
            "WHERE keys.sandbox_id=? ORDER BY calls.started",
            (sandbox_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        conn = self._conn()
        active = conn.execute("SELECT COUNT(*) FROM keys WHERE revoked IS NULL").fetchone()[0]
        inflight = conn.execute("SELECT COUNT(*) FROM calls WHERE state='reserved'").fetchone()[0]
        unreconciled = conn.execute(
            "SELECT COUNT(*) FROM calls WHERE state IN ('ambiguous', 'cancelled')"
        ).fetchone()[0]
        return {"active_keys": active, "inflight": inflight, "unreconciled": unreconciled}
