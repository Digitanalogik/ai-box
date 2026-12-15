"""Single writer in a trusted private directory. Serialize adapters with lock."""
import json
import os
import sqlite3
import stat
from threading import RLock

from jsonschema import Draft202012Validator, FormatChecker

from controller.policy import POLICY_HASH, ROOT, parse


def validator(name):
    schema = parse((ROOT / f"contracts/{name}.schema.json").read_bytes())
    return Draft202012Validator(schema, format_checker=FormatChecker())


DECISION = validator("decision")
RECEIPT = validator("action_receipt")
KEY = ("decision_id", "run_id", "attempt", "policy_digest")


class Journal:
    def __init__(self, path):
        self.lock = RLock()
        # Set permissions before SQLite creates the WAL and shared-memory files.
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("unsafe journal")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.sql = self.db.execute
        if self.sql("PRAGMA journal_mode=WAL").fetchone() != ("wal",):
            raise RuntimeError("WAL unavailable")
        self.db.executescript("""
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS runs(
                run TEXT, attempt INTEGER, container TEXT UNIQUE, binding TEXT,
                gap INTEGER DEFAULT 0, quarantined INTEGER DEFAULT 0,
                first_stop TEXT, watermark INTEGER DEFAULT -1, PRIMARY KEY(run,attempt));
            CREATE TABLE IF NOT EXISTS streams(
                run TEXT, attempt INTEGER, source TEXT, epoch TEXT, seq INTEGER DEFAULT 0,
                sealed INTEGER DEFAULT 0, PRIMARY KEY(run,attempt,source));
            CREATE TABLE IF NOT EXISTS events(
                run TEXT, attempt INTEGER, id TEXT, body TEXT, PRIMARY KEY(run,attempt,id));
            CREATE TABLE IF NOT EXISTS highs(
                run TEXT, attempt INTEGER, family TEXT, stamp INTEGER, event TEXT,
                PRIMARY KEY(run,attempt,family));
            CREATE TABLE IF NOT EXISTS decisions(
                run TEXT, attempt INTEGER, id TEXT PRIMARY KEY, body TEXT);
            CREATE INDEX IF NOT EXISTS by_run ON decisions(run,attempt);
            CREATE TABLE IF NOT EXISTS receipts(
                run TEXT, attempt INTEGER, decision TEXT, step TEXT, status TEXT, body TEXT,
                PRIMARY KEY(decision,step,status));
            CREATE INDEX IF NOT EXISTS by_target ON receipts(run,attempt);
        """)
        self.pending = 0
        self.failed = False
        self.emergency = {}
        self.enforcing = set()

    def flush(self):
        try:
            self.db.commit()
            self.pending = 0
            # PASSIVE never latches on a concurrent reader's WAL snapshot (CBN-07b);
            # genuine sqlite3.Errors below still set failed=True and raise.
            self.sql("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
        except sqlite3.Error:
            self.failed = True
            raise

    def close(self):
        with self.lock:
            try:
                self.flush()
            finally:
                self.db.close()

    def append(self, event, *, batch=True):
        """Internal batch path for validated normal observations."""
        self.sql("INSERT INTO events VALUES(?,?,?,?)", (
            event["run_id"], event["attempt"], event["event_id"], json.dumps(event)))
        self.pending += 1
        if batch and self.pending >= 256:
            self.db.commit()
            self.pending = 0

    def decide(self, d):
        DECISION.validate(d)
        if type(d["attempt"]) is not int or d["policy_digest"] != POLICY_HASH:
            raise ValueError("invalid decision binding")
        target = d["run_id"], d["attempt"]
        if d["action"] == "STOP_AND_QUARANTINE":
            self.sql("""UPDATE runs SET quarantined=1, first_stop=coalesce(first_stop,?)
                        WHERE run=? AND attempt=?""", (d["decision_id"], *target))
        self.sql("INSERT INTO decisions VALUES(?,?,?,?)",
                 (*target, d["decision_id"], json.dumps(d)))
        self.flush()

    def record(self, d, receipt):
        RECEIPT.validate(receipt)
        if type(receipt["attempt"]) is not int or any(receipt[k] != d[k] for k in KEY):
            raise ValueError("receipt binding")
        self.sql("INSERT INTO receipts VALUES(?,?,?,?,?,?)", (
            d["run_id"], d["attempt"], d["decision_id"], receipt["subaction"],
            receipt["status"], json.dumps(receipt)))
        self.flush()
