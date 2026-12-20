"""Trusted local adapters submit observations. The Unix API is read-only."""
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import re
from socketserver import ThreadingUnixStreamServer
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic_ns
from urllib.parse import parse_qsl, urlsplit

from jsonschema import ValidationError

from controller.policy import POLICY, POLICY_HASH, RULES, classify
from observe.decision import HOLD, READY, STOP, fact
from observe.events import uid, utc, validate
from observe.wal import DECISION


def classify_path(path, *, resolved=False):
    return classify(path, resolved=resolved)


def tick(value):
    return type(value) is int and 0 <= value < 2**63


class Collector:
    """One trusted writer. Use fresh container IDs and host monotonic nanoseconds."""
    def __init__(self, journal, enforce, clock=monotonic_ns):
        self.store = journal
        self.sql = journal.sql
        self.enforce = enforce
        self.clock = clock
        self.recover()

    def recover(self):
        """Replay the first stop per current attempt through an idempotent enforcer."""
        cursor = 0
        failure = None
        while True:
            with self.store.lock:
                row = self.sql("""
                    SELECT r.rowid,d.body FROM runs r JOIN decisions d ON d.id=r.first_stop
                    WHERE r.rowid>? AND r.attempt=(SELECT max(attempt) FROM runs WHERE run=r.run)
                    ORDER BY r.rowid LIMIT 1
                """, (cursor,)).fetchone()
            if not row:
                break
            cursor, body = row
            try:
                self.enforce(json.loads(body))
            except Exception as exc:
                failure = exc  # still dispatch other pending stops
        if failure:
            raise failure

    def register(self, binding, channels):
        b = asdict(binding)
        target = binding.run_id, binding.attempt
        if (binding.policy_digest != POLICY_HASH or type(binding.attempt) is not int
                or not 1 <= binding.attempt < 2**53 or "sensor" not in channels
                or not re.fullmatch("[a-f0-9]{32}", binding.run_id)
                or not re.fullmatch("[a-f0-9]{64}", binding.container_id)
                or len(set(channels.values())) != len(channels)):
            raise ValueError("invalid registration")
        with self.store.lock:
            if self.store.failed:
                raise sqlite3.OperationalError("journal failed")
            if binding.run_id in self.store.enforcing:
                raise ValueError("containment in progress")
            if self.sql("SELECT 1 FROM runs WHERE run=? AND attempt>=?", target).fetchone():
                raise ValueError("stale registration")
            self.store.flush()
            with self.store.db:
                self.sql("INSERT INTO runs(run,attempt,container,binding) VALUES(?,?,?,?)",
                         (*target, binding.container_id, json.dumps(b)))
                for source, epoch in channels.items():
                    self.sql("INSERT INTO streams(run,attempt,source,epoch) VALUES(?,?,?,?)",
                             (*target, source, epoch))
            self.store.flush()

    def _active(self, sandbox):
        return self.sql("""SELECT run,attempt,binding,gap,quarantined,watermark FROM runs r
            WHERE container=? AND attempt=(SELECT max(attempt) FROM runs WHERE run=r.run)
            """, (sandbox,)).fetchone()

    def advance(self, sandbox, watermark):
        """Trusted adapter certifies all streams processed through this time."""
        with self.store.lock:
            row = self._active(sandbox)
            if not row or not tick(watermark) or not row[5] <= watermark <= self.clock():
                raise ValueError("invalid watermark")
            if self.sql("SELECT 1 FROM streams WHERE run=? AND attempt=? AND seq=0",
                        row[:2]).fetchone():
                raise ValueError("source not ready")
            self.sql("UPDATE runs SET watermark=? WHERE container=?", (watermark, sandbox))
            self.store.flush()

    def evidence(self, sandbox, t_req=None):
        with self.store.lock:
            now = self.clock()
            t = now if t_req is None else t_req
            row = self._active(sandbox)
            if not row or self.store.failed or not tick(t):
                return {"ready": False}
            run, attempt, _, gap, quarantined, watermark = row
            sealed, = self.sql("""SELECT min(sealed)=1 AND max(sealed)=1 FROM streams
                                  WHERE run=? AND attempt=?""", row[:2]).fetchone()
            rules = [code for code, in self.sql("""
                SELECT DISTINCT value FROM decisions, json_each(body, '$.rules')
                WHERE run=? AND attempt=? ORDER BY value""", row[:2])]
            return dict(run_id=run, attempt=attempt, gap=bool(gap), quarantined=bool(quarantined),
                        sealed=bool(sealed), rules=rules, watermark=watermark, collector_ns=now,
                        ready=not gap and not quarantined and t <= watermark <= now)

    def finalize(self, sandbox):
        """Review eligibility only. Quarantine remains latched independently."""
        with self.store.lock:
            if self.store.failed:
                raise sqlite3.OperationalError("journal failed")
            evidence = self.evidence(sandbox, 0)
            if "run_id" not in evidence:
                raise ValueError("unknown or stale sandbox")
            rules = evidence["rules"]
            complete = evidence["sealed"] and not evidence["gap"]
            if not complete:
                category = "telemetry_gap"
            elif evidence["quarantined"]:
                category = "policy_violation"
            elif "AS-091" in rules:
                category = "unclear_target"
            elif rules == ["AS-050"]:
                category = "risk_change"
            else:
                category = "policy_violation" if rules else "none"
            d = dict(schema="sandbox.decision.v1", decision_id=uid(), run_id=evidence["run_id"],
                     attempt=evidence["attempt"], policy_digest=POLICY_HASH, decided_at=utc(),
                     action=READY if category == "none" else HOLD, hold_category=category,
                     rules=rules, event_ids=[], evidence_complete=complete, drain_host=evidence["gap"])
            self.store.decide(d)
            return d

    def correlate(self, target, family, event_id):
        window = POLICY["control_window"]
        now = self.clock()
        return [r[0] for r in self.sql(
            "SELECT event FROM highs WHERE run=? AND attempt=? AND family!=? AND stamp BETWEEN ? AND ?",
            (*target, family, now - window["seconds"] * 10**9, now))] + [event_id]

    def ingest(self, sandbox, channel, event):
        """Sandbox and channel come from the trusted transport, never the payload."""
        with self.store.lock:
            try:
                result = self._ingest(sandbox, channel, event)
            except sqlite3.Error:
                self.store.failed = True
                self.store.db.rollback()
                raise

        if result is None:
            return
        d, dispatch, failure = result
        if failure:
            try:
                self.enforce(d, emergency_container=sandbox)
            finally:
                with self.store.lock:
                    self.store.emergency.pop(d["decision_id"], None)
            raise failure
        if dispatch:
            self.enforce(d)
        return d

    def _ingest(self, sandbox, channel, event):
        row = self._active(sandbox)
        if not row:
            return  # unrelated host activity
        target = row[:2]
        stream = self.sql("SELECT epoch,seq,sealed FROM streams WHERE run=? AND attempt=? AND source=?",
                          (*target, channel)).fetchone()
        try:
            validate(event)
            valid = (stream and event["source"] == channel and event["source_epoch"] == stream[0]
                     and all(event[k] == v for k, v in json.loads(row[2]).items()))
        except (ValidationError, ValueError, TypeError, KeyError, RecursionError):
            valid = False
        ids = []
        gap = not valid
        name = "coverage_gap"
        if valid:
            ids = [event["event_id"]]
            prior = self.sql("SELECT body FROM events WHERE run=? AND attempt=? AND id=?",
                             (*target, ids[0])).fetchone()
            if prior and json.loads(prior[0]) == event:
                return
            seq, kind = event["sequence"], event["event"]
            gap = bool(prior or stream[2] or seq != stream[1] + 1 or event.get("dropped")
                       or (seq == 1) != (kind == "source_ready") or kind == "coverage_gap")
            name = fact(event)
        if gap:
            name = name or "coverage_gap"
        if not name:
            lifecycle = kind in ("source_ready", "source_sealed")
            self._save_event(target, event, False, batch=not lifecycle)
            if lifecycle:
                # batch=False also serves decisions, which commit separately.
                self.store.flush()
            return
        code, level, action = RULES[name]
        rules = {code}
        if gap:
            rules.add("AS-090")
        high = level == "high" and name != "coverage_gap"
        if high:
            ids = self.correlate(target, name, ids[0])
            if len(ids) >= POLICY["control_window"]["high_count"]:
                rules.add("AS-100")
                action = STOP
        category = {"coverage_gap": "telemetry_gap", "unclear_target": "unclear_target",
                    "risky_tool_proposed": "risk_change"}.get(name, "policy_violation")
        d = dict(schema="sandbox.decision.v1", decision_id=uid(), run_id=row[0], attempt=row[1],
                 policy_digest=POLICY_HASH, decided_at=utc(), action=action, hold_category=category,
                 rules=sorted(rules), event_ids=sorted(set(ids)), evidence_complete=False,
                 drain_host=bool(gap or row[3]))
        dispatch = action == STOP and not row[4]
        try:
            if valid:
                self._save_event(target, event, prior, batch=False)
            if gap:
                self.sql("UPDATE runs SET gap=1 WHERE container=?", (sandbox,))
            if high:
                self.sql("INSERT OR REPLACE INTO highs VALUES(?,?,?,?,?)",
                         (*target, name, self.clock(), event["event_id"]))
            self.store.decide(d)
        except sqlite3.Error as exc:
            if not dispatch:
                raise
            self.store.failed = True
            self.store.db.rollback()
            DECISION.validate(d)
            self.store.emergency[d["decision_id"]] = (json.dumps(d), sandbox)
            return d, True, exc
        return d, dispatch, None

    def _save_event(self, target, event, prior, *, batch):
        # 0 open, 1 sealed cleanly, 2 sealed with drops (sticky).
        seal = 2 if event.get("dropped") else int(event["event"] == "source_sealed")
        self.sql("""UPDATE streams SET seq=max(seq,?),sealed=max(sealed,?)
                    WHERE run=? AND attempt=? AND source=?""",
                 (event["sequence"], seal, *target, event["source"]))
        if not prior:
            self.store.append(event, batch=batch)

    def server(self, path):
        collector = self
        path = Path(path).absolute()

        class Server(ThreadingUnixStreamServer):
            daemon_threads = True
            published = None

            def server_close(self):
                super().server_close()
                if self.published is not None:
                    original, self.published = self.published, None
                    try:
                        if os.path.samestat(original, path.lstat()):
                            path.unlink()
                    except FileNotFoundError:
                        pass

        class Handler(BaseHTTPRequestHandler):
            timeout = 2

            def log_message(self, *args):
                pass

            def do_GET(self):
                try:
                    url = urlsplit(self.path)
                    pairs = parse_qsl(url.query, strict_parsing=True, max_num_fields=3)
                    args = dict(pairs)
                    if len(args) != len(pairs):
                        raise ValueError
                    if url.path == "/metrics":
                        with collector.store.lock:
                            runs, gaps, stops = collector.sql(
                                "SELECT count(*),total(gap),total(quarantined) FROM runs").fetchone()
                        body = f"sandbox_runs {runs}\nsandbox_gaps {gaps}\nsandbox_stops {stops}\n"
                        return self.reply(200, body.encode(), "text/plain")
                    if url.path == "/health":
                        with collector.store.lock:
                            collector.sql("SELECT count(*) FROM runs").fetchone()
                            ok = not collector.store.failed
                        return self.reply(200 if ok else 503, json.dumps({"ok": ok}).encode())
                    if url.path not in ("/barrier", "/evidence"):
                        return self.send_error(404)
                    sync = args.pop("sync", None)
                    if sync is not None:
                        if url.path != "/barrier" or sync != "1":
                            raise ValueError
                        if "t" in args and not re.fullmatch("[0-9]{1,19}", args.pop("t")):
                            raise ValueError
                        if set(args) != {"sandbox_id"}:
                            raise ValueError
                        req_t = None
                    else:
                        stamp = args.pop("t", "0" if url.path == "/evidence" else "")
                        if set(args) != {"sandbox_id"} or not re.fullmatch("[0-9]{1,19}", stamp):
                            raise ValueError
                        req_t = int(stamp)
                    with collector.store.lock:
                        if collector.store.failed:
                            raise sqlite3.OperationalError("journal failed")
                        data = collector.evidence(args["sandbox_id"], req_t)
                    self.reply(200, json.dumps(data).encode())
                except (ValueError, sqlite3.Error):
                    self.reply(503, b'{"ready":false}')

            def reply(self, status, body, mime="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        # Publish only after chmod, without changing process-wide umask or replacing a peer.
        with TemporaryDirectory(dir=Path(path).parent) as tmp:
            private = str(Path(tmp) / "s")
            server = Server(private, Handler)
            try:
                os.chmod(private, 0o660)
                identity = os.stat(private)
                os.link(private, path)
                server.published = identity
                return server
            except OSError:
                server.server_close()
                raise
