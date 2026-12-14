"""Schema and cross-record binding tests for Backlog 0.7 (decision & action_receipt) and M0 fixes."""
import contextlib
import hashlib
import io
import json
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from controller.policy import POLICY_HASH, ROOT, parse
from observe.events import Binding, LocalSource, uid, validate as validate_audit
import tools.runsc_preflight as pf


DECISION_SCHEMA = parse((ROOT / "contracts/decision.schema.json").read_bytes())
RECEIPT_SCHEMA = parse((ROOT / "contracts/action_receipt.schema.json").read_bytes())
Draft202012Validator.check_schema(DECISION_SCHEMA)
Draft202012Validator.check_schema(RECEIPT_SCHEMA)
DECISION_VALIDATOR = Draft202012Validator(DECISION_SCHEMA)
RECEIPT_VALIDATOR = Draft202012Validator(RECEIPT_SCHEMA)


def validate_pair(decision, receipt):
    """Validate both records and enforce cross-record attempt/decision binding."""
    DECISION_VALIDATOR.validate(decision)
    RECEIPT_VALIDATOR.validate(receipt)
    for field in ("attempt",):
        if type(decision[field]) is not int or type(receipt[field]) is not int:
            raise ValueError("invalid integer")
    if receipt["latency_ms"] is not None and type(receipt["latency_ms"]) is not int:
        raise ValueError("invalid latency integer")
    for key in ("decision_id", "run_id", "attempt", "policy_digest"):
        if receipt[key] != decision[key]:
            raise ValueError(f"receipt {key} does not match decision")


def sample_decision(**overrides):
    base = {
        "schema": "sandbox.decision.v1",
        "decision_id": "a" * 32,
        "run_id": "b" * 32,
        "attempt": 1,
        "policy_digest": POLICY_HASH,
        "decided_at": "2026-12-14T18:00:00.123456Z",
        "action": "STOP_AND_QUARANTINE",
        "hold_category": "policy_violation",
        "rules": ["AS-004"],
        "event_ids": ["c" * 32],
        "evidence_complete": True,
        "drain_host": False,
    }
    return base | overrides


def sample_receipt(**overrides):
    base = {
        "schema": "sandbox.action_receipt.v1",
        "receipt_id": "d" * 32,
        "decision_id": "a" * 32,
        "run_id": "b" * 32,
        "attempt": 1,
        "policy_digest": POLICY_HASH,
        "subaction": "revoke_gateway_key",
        "status": "VERIFIED",
        "recorded_at": "2026-12-14T18:00:00.200000Z",
        "latency_ms": 42,
        "proof_ref": "gw:revoked:7f3a9c12",
    }
    return base | overrides


class DecisionAndReceiptContracts(unittest.TestCase):
    def test_valid_stop_hold_and_ready_decisions(self):
        DECISION_VALIDATOR.validate(sample_decision())
        DECISION_VALIDATOR.validate(sample_decision(
            action="HOLD",
            hold_category="telemetry_gap",
            rules=["AS-090"],
            event_ids=[],
            evidence_complete=False,
            drain_host=True,
        ))
        DECISION_VALIDATOR.validate(sample_decision(
            action="READY_FOR_REVIEW",
            hold_category="none",
            rules=[],
            event_ids=["e" * 32],
            evidence_complete=True,
            drain_host=False,
        ))

    def test_ready_for_review_rejects_incomplete_or_dirty_state(self):
        bad_ready = (
            dict(hold_category="risk_change"),
            dict(rules=["AS-001"]),
            dict(evidence_complete=False),
            dict(drain_host=True),
        )
        for patch in bad_ready:
            with self.subTest(patch):
                rec = sample_decision(**(dict(
                    action="READY_FOR_REVIEW",
                    hold_category="none",
                    rules=[],
                    evidence_complete=True,
                    drain_host=False,
                ) | patch))
                with self.assertRaises(ValidationError):
                    DECISION_VALIDATOR.validate(rec)

    def test_hold_requires_typed_category(self):
        with self.assertRaises(ValidationError):
            DECISION_VALIDATOR.validate(sample_decision(action="HOLD", hold_category="none"))

    def test_stop_requires_rule_and_event_reference(self):
        with self.assertRaises(ValidationError):
            DECISION_VALIDATOR.validate(sample_decision(rules=[]))
        with self.assertRaises(ValidationError):
            DECISION_VALIDATOR.validate(sample_decision(event_ids=[]))

    def test_decision_rejects_extra_fields_and_audit_events(self):
        with self.assertRaises(ValidationError):
            DECISION_VALIDATOR.validate(sample_decision(command="docker kill sbx"))
        src = LocalSource(Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, "docker-local", "4" * 64), "sensor")
        audit_ev = src.emit("source_ready")
        with self.assertRaises(ValidationError):
            DECISION_VALIDATOR.validate(audit_ev)
        with self.assertRaises(ValidationError):
            RECEIPT_VALIDATOR.validate(audit_ev)

    def test_receipt_statuses_and_proof_ref_invariant(self):
        RECEIPT_VALIDATOR.validate(sample_receipt(status="REQUESTED", latency_ms=None, proof_ref=None))
        RECEIPT_VALIDATOR.validate(sample_receipt(status="PARTIAL", latency_ms=15, proof_ref=None))
        RECEIPT_VALIDATOR.validate(sample_receipt(status="FAILED", latency_ms=50, proof_ref=None))
        RECEIPT_VALIDATOR.validate(sample_receipt(status="VERIFIED", latency_ms=42, proof_ref="docker:paused:1234abcd"))
        with self.assertRaises(ValidationError):
            RECEIPT_VALIDATOR.validate(sample_receipt(status="VERIFIED", proof_ref=None))
        with self.assertRaises(ValidationError):
            RECEIPT_VALIDATOR.validate(sample_receipt(status="VERIFIED", latency_ms=None))
        with self.assertRaises(ValidationError):
            RECEIPT_VALIDATOR.validate(sample_receipt(status="REQUESTED", proof_ref="gw:premature:1234"))
        with self.assertRaises(ValidationError):
            RECEIPT_VALIDATOR.validate(sample_receipt(extra="not_allowed"))

    def test_cross_record_binding_rejects_mismatched_attempt_or_decision(self):
        dec = sample_decision()
        rcpt = sample_receipt()
        validate_pair(dec, rcpt)
        for mismatch in (
            dict(decision_id="f" * 32),
            dict(run_id="f" * 32),
            dict(attempt=2),
            dict(policy_digest="0" * 64),
        ):
            with self.subTest(mismatch):
                with self.assertRaises(ValueError):
                    validate_pair(dec, sample_receipt(**mismatch))


class StandaloneRuntimeAndPreflightFixes(unittest.TestCase):
    def test_standalone_runtimes_allow_null_pod_uid(self):
        for runtime in ("docker-local", "gvisor-standalone"):
            src = LocalSource(Binding(uid(), 1, "1" * 64, "2" * 64, "3" * 64, runtime, "4" * 64), "sensor")
            ev = src.emit("source_ready")
            validate_audit(ev)
            self.assertIsNone(ev["pod_uid"])

    def test_required_points_exclude_nonexistent_ftruncate(self):
        self.assertNotIn("syscall/ftruncate/enter", pf.NEED["points"])
        self.assertNotIn("syscall/ftruncate/exit", pf.NEED["points"])
        self.assertIn("syscall/openat/enter", pf.NEED["points"])
        self.assertIn("syscall/openat/exit", pf.NEED["points"])

    def test_sigxfsz_maps_to_output_limit(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        exe = Path(tmp.name) / "runsc"
        exe.write_bytes(b"fixture")
        digest = hashlib.sha256(b"fixture").hexdigest()
        manifest = {"version": "release-fixture", "runsc_sha256": digest}

        def fail_sigxfsz(cmd):
            raise subprocess.CalledProcessError(-signal.SIGXFSZ, cmd, b"", b"")

        record, failures = pf.run_preflight(str(exe), manifest, fail_sigxfsz)
        self.assertIn("OUTPUT_LIMIT", failures)
        self.assertFalse(record["metadata_verified"])

    def test_cli_accepts_explicit_runsc_path(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        exe = d / "custom-runsc"
        exe.write_bytes(b"fixture-bin")
        digest = hashlib.sha256(b"fixture-bin").hexdigest()
        pin = d / "pinned.json"
        pin.write_text(json.dumps({
            "version": "release-fixture",
            "release_ref": "https://github.com/google/gvisor/releases/tag/release-fixture",
            "runsc_sha256": digest,
        }), encoding="utf-8")
        records = d / "records"
        fields = "|".join(pf.NEED["context"])
        meta_lines = [f"POINTS ({len(pf.NEED['points'])})"]
        meta_lines += [f"Name: {p}, optional fields: [fd_path], context fields: [{fields}]" for p in pf.NEED["points"]]
        meta_bytes = ("\n".join(meta_lines + ["", "SINKS (1)", "Name: remote"]) + "\n").encode()

        def fake_run(cmd, **kwargs):
            out = f"runsc version release-fixture\nspec: 1.2.0\n".encode() if cmd[-1] == "--version" else meta_bytes
            return subprocess.CompletedProcess(cmd, 0, out, b"")

        stdout, stderr = io.StringIO(), io.StringIO()
        with (mock.patch.object(pf.shutil, "which", lambda _name: None),
              mock.patch.object(pf.subprocess, "run", fake_run),
              contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr)):
            pf.main(["--runsc", str(exe), "--manifest", str(pin), "--record-dir", str(records)])
        saved = list(records.glob("*.json"))
        self.assertEqual(len(saved), 1)
        data = json.loads(saved[0].read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "metadata_verified")
        self.assertTrue(data["metadata_verified"])


if __name__ == "__main__":
    unittest.main()
