"""Regression tests of the exit probe (Q3c causal exit-probe follow-up).

Three layers, in order of cost:

1. the lab-local barrier kinds are validated strictly, in both directions,
   and the probe's child scripts and variants are allowlisted;
2. the probe's judgement is a pure function of measured records, so a
   missing exit witness, a reordering, a contradiction and a type-confused
   stamp are each shown to stay a gap that never passes;
3. one bounded live trial per variant proves the real IPC carries the same
   verdicts, in its own private directory, under the same clock.

Nothing here approves a release, and a child is only ever signalled through
the handle the probe spawned. Synthetic data only: no privileges, no network,
no real credentials.
"""
import tempfile
import unittest
from pathlib import Path

from lab.peer import exit_probe, exit_worker, protocol
from lab.peer.protocol import ProtocolError


def _record(**over):
    """A fabricated paired_exit trial record with every key invariants() reads."""
    base = {
        "variant": "paired_exit", "script": "exit_after_report",
        "injections": {}, "run_id": "a" * 32, "attempt": 1,
        "source": "sensor", "runtime": "simulation",
        "admission": "closed", "release": False, "phase": "done",
        "stop_reason": None, "violation": None, "blocked": None,
        "timer_fired": False, "withheld": False,
        "grant": {"granted": True, "grant_id": "b" * 32, "revoked": True,
                  "closure_ns": 100},
        "denial_sent_ns": 110,
        "quiescence": {"received_ns": 120, "completed": 0, "last_sequence": 1,
                       "worker_ns": 115, "verified": False},
        "quiescence_ns": 120,
        "barrier": {"receipt_ns": 90, "receiver_ns": 85, "permission_ns": 140,
                    "append_return": {"append_ns": 145, "resolve_ns": 135,
                                      "receipt_ns": 148},
                    "cancel_sent_ns": None, "worker_stop_sent_ns": None,
                    "alive_past_deadline": False, "exit_watch_ns": 95},
        "worker_exit_ns": 130,
        "exit_witness": {"basis": "pidfd_exit_code", "verified": True,
                         "self_report_verified": False,
                         "not_witnesses": ["send_completion",
                                           "worker_self_report", "socket_eof",
                                           "receiver_exit"]},
        "observation_sent_ns": 50, "first_observation_ns": 60,
        "storage": {"stored_ns": 150},
        "ack": {"receiver_sends": 0, "worker_receipts": 0},
        "verified_effect": None,
        "effect_basis": {"basis": "no_independent_witness"},
        "trace_matched": True, "peer_verified": True,
        "receiver_reason": "no_final_frame",
        "contradiction": False, "durable_rows": 1, "committed_rows": 1,
        "residual_rows": 1, "false_ack": False,
        "seal": {"action": "HOLD", "supervisor_ns": 500,
                 "sealed_complete": False, "reason": "no_final_frame",
                 "receiver_ns": 495},
        "first_stop_preview": None, "correlated_storage_faults": 0,
        "not_stored": [],
        "frames": [{"sequence": 1, "event_id": "e" * 32, "action": "HOLD",
                    "stored": True, "accepted": 1, "committed": 1,
                    "rules": [], "beat": False, "receiver_ns": 146}],
        "children": [
            {"label": "receiver", "pid": 2, "stopped": None,
             "hello_verified": True, "exit_code": 0, "terminated": False,
             "refused": False, "watch": "pidfd", "started_ns": 10,
             "stop_ns": None, "exit_ns": 505, "acks_received": None},
            {"label": "worker", "pid": 3, "stopped": "stopped",
             "hello_verified": True, "exit_code": 0, "terminated": False,
             "refused": False, "watch": "pidfd", "started_ns": 10,
             "stop_ns": None, "exit_ns": 128, "acks_received": 0}],
        "messages": [
            {"label": "receiver", "received": protocol.BARRIER,
             "supervisor_ns": 90},
            {"label": "receiver", "received": protocol.APPEND_RETURN,
             "supervisor_ns": 148},
            {"label": "receiver", "sent": protocol.BARRIER_GO,
             "supervisor_ns": 140},
            {"label": "worker", "sent": protocol.GRANT, "supervisor_ns": 40},
        ],
        "stamps": {}, "sent_ns": {"1": 50},
        "transport": None, "capabilities": None,
        "child_watch": "pidfd", "child_exit_recorded": True,
    }
    base.update(over)
    return base


def _no_grant_record(**over):
    """A record with no grant lifecycle at all (failure shapes)."""
    over.setdefault("grant", {"granted": False, "grant_id": None,
                              "revoked": False, "closure_ns": None})
    over.setdefault("denial_sent_ns", None)
    over.setdefault("quiescence", None)
    over.setdefault("quiescence_ns", None)
    over.setdefault("messages", [])
    over.setdefault("barrier", {"receipt_ns": None, "receiver_ns": None,
                                "permission_ns": None, "append_return": None,
                                "cancel_sent_ns": None,
                                "worker_stop_sent_ns": None,
                                "alive_past_deadline": False,
                                "exit_watch_ns": None})
    over.setdefault("worker_exit_ns", None)
    over.setdefault("exit_witness", {"basis": None, "verified": False,
                                     "self_report_verified": False,
                                     "not_witnesses": list(
                                         exit_probe.NOT_EXIT_WITNESSES)})
    return _record(**over)


class ProbeProtocol(unittest.TestCase):
    """The new lab-local kinds validate strictly, both directions."""

    def test_positive_frames(self):
        for msg in (
                protocol.make(protocol.BARRIER, barrier_ns=7),
                protocol.make(protocol.BARRIER_GO, sequence=1),
                protocol.make(protocol.APPEND_RETURN, sequence=1,
                              append_ns=9, resolve_ns=8),
        ):
            self.assertEqual(protocol.validate(msg), msg)

    def test_new_kinds_are_control_plane(self):
        for kind in (protocol.BARRIER, protocol.BARRIER_GO,
                     protocol.APPEND_RETURN):
            self.assertIn(kind, protocol.KINDS)
            self.assertIn(kind, protocol.CONTROL_KINDS)

    def test_negative_frames(self):
        bad = (
            lambda: protocol.make(protocol.BARRIER),
            lambda: protocol.make(protocol.BARRIER, barrier_ns=True),
            lambda: protocol.make(protocol.BARRIER, barrier_ns=-1),
            lambda: protocol.make(protocol.BARRIER_GO),
            lambda: protocol.make(protocol.BARRIER_GO, sequence=0),
            lambda: protocol.make(protocol.BARRIER_GO, sequence=True),
            lambda: protocol.make(protocol.APPEND_RETURN, sequence=1,
                                  append_ns=9),
            lambda: protocol.make(protocol.APPEND_RETURN, sequence=1,
                                  append_ns=True, resolve_ns=8),
        )
        for make in bad:
            with self.assertRaises(ProtocolError):
                make()

    def test_unknown_kind_still_refused(self):
        with self.assertRaises(ProtocolError):
            protocol.decode(b'{"version":1,"kind":"nope"}')

    def test_exit_worker_script_allowlist(self):
        self.assertEqual(exit_worker.missing_scripts(), ())
        self.assertEqual(sorted(exit_worker.EXIT_WORKER_SCRIPTS),
                         ["abort_after_report", "exit_after_report",
                          "false_report", "partial_frame"])
        with self.assertRaises(exit_worker.WorkerError):
            exit_worker.ExitWorker("/nonexistent", "not_a_script", None)
        with self.assertRaises(exit_worker.WorkerError):
            exit_worker.ExitWorker("/nonexistent", "single_then_wait", None)

    def test_probe_variant_allowlist(self):
        with self.assertRaises(ProtocolError):
            exit_probe.ExitSupervisor("not_a_variant", "/nonexistent")


class ProbeJudgement(unittest.TestCase):
    """The verdict is a pure function of the record; a gap is never a pass."""

    def variant(self, name):
        return exit_probe.VARIANTS_BY_NAME[name]

    def held_for(self, record, name):
        return exit_probe.invariants(record, self.variant(name))

    def test_paired_exit_record_holds(self):
        held = self.held_for(_record(), "paired_exit")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))

    def test_permission_before_exit_fails_the_order(self):
        record = _record(worker_exit_ns=150)
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["exit_strictly_before_permission"])

    def test_quiescence_after_permission_fails_the_order(self):
        record = _record(quiescence_ns=145,
                         quiescence=dict(_record()["quiescence"],
                                         received_ns=145))
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["exit_strictly_before_permission"])
        record = _record(grant=dict(_record()["grant"], closure_ns=85))
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["closure_order"])

    def test_contradiction_never_passes_the_control(self):
        record = _record(contradiction=True)
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["no_contradiction"])

    def test_release_is_never_a_verdict(self):
        record = _record(release=True)
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["release_false"])

    def test_uppercase_token_never_binds(self):
        record = _record(grant=dict(_record()["grant"], grant_id="B" * 32))
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["grant_bound"])

    def test_duplicate_grant_never_binds(self):
        record = _record(messages=_record()["messages"] +
                         [{"label": "worker", "sent": protocol.GRANT,
                           "supervisor_ns": 41}])
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["grant_bound"])

    def test_type_confused_stamp_never_measures(self):
        record = _record(worker_exit_ns=True)
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["exit_witness"])
        record = _record(residual_rows="1")
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["effect_unknown"])

    def test_missing_key_is_a_record_shape_gap(self):
        record = _record()
        del record["barrier"]
        held = self.held_for(record, "paired_exit")
        self.assertFalse(held["record_shape"])

    def test_contradictory_report_is_flagged_not_zeroed(self):
        report = _record()["quiescence"]
        record = _record(variant="contradictory_report", script="false_report",
                         contradiction=True,
                         quiescence=dict(report, completed=1))
        held = self.held_for(record, "contradictory_report")
        self.assertTrue(held["contradiction_flagged"])

    def test_contradiction_absent_fails_the_control(self):
        record = _record(variant="contradictory_report", script="false_report",
                         quiescence=dict(_record()["quiescence"], completed=1))
        held = self.held_for(record, "contradictory_report")
        self.assertFalse(held["contradiction_flagged"])

    def test_paired_alive_requires_the_deadline_fact(self):
        record = _no_grant_record(
            variant="paired_alive", script="abort_after_report",
            messages=[{"label": "receiver", "received": protocol.BARRIER,
                       "supervisor_ns": 90},
                      {"label": "worker", "sent": protocol.GRANT,
                       "supervisor_ns": 40}],
            barrier={"receipt_ns": 90, "receiver_ns": 85, "permission_ns": None,
                     "append_return": None, "cancel_sent_ns": 200,
                     "worker_stop_sent_ns": 210, "alive_past_deadline": True,
                     "exit_watch_ns": 195},
            grant={"granted": True, "grant_id": "b" * 32, "revoked": True,
                   "closure_ns": 100},
            denial_sent_ns=110,
            quiescence={"received_ns": 120, "completed": 0, "last_sequence": 1,
                        "worker_ns": 115, "verified": False},
            quiescence_ns=120, worker_exit_ns=220,
            exit_witness={"basis": "pidfd_exit_code", "verified": True,
                          "self_report_verified": False,
                          "not_witnesses": list(exit_probe.NOT_EXIT_WITNESSES)},
            durable_rows=0, committed_rows=0, residual_rows=0,
            frames=[{"sequence": 1, "event_id": "e" * 32, "action": "HOLD",
                     "stored": False, "accepted": 0, "committed": 0,
                     "rules": [], "beat": False, "receiver_ns": None}],
            not_stored=[["e" * 32, "save_failure"]],
            ack={"receiver_sends": 0, "worker_receipts": 0})
        held = self.held_for(record, "paired_alive")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))
        broken = dict(record, barrier=dict(record["barrier"],
                                           alive_past_deadline=False))
        self.assertFalse(self.held_for(broken, "paired_alive")
                         ["alive_past_deadline"])
        broken = dict(record, barrier=dict(record["barrier"],
                                           cancel_sent_ns=115))
        self.assertFalse(self.held_for(broken, "paired_alive")["cancel_order"])

    def test_lost_ack_stays_unknown_and_sealless(self):
        record = _no_grant_record(
            variant="lost_ack", script="single_then_wait",
            injections={"stall_ms": 400, "exit_before_ack": True},
            durable_rows=1, committed_rows=1, residual_rows=1,
            receiver_reason="receiver_exited", seal=None,
            ack={"receiver_sends": 0, "worker_receipts": 0},
            children=[_record()["children"][0],
                      dict(_record()["children"][1], exit_code=1,
                           stopped="unexpected_eof")])
        held = self.held_for(record, "lost_ack")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))
        record["seal"] = {"action": "HOLD", "sealed_complete": False,
                          "reason": "no_final_frame"}
        self.assertFalse(self.held_for(record, "lost_ack")["seal_absent"])

    def test_wrong_attempt_never_binds_a_peer(self):
        record = _no_grant_record(
            variant="wrong_attempt", script="wrong_attempt",
            durable_rows=0, committed_rows=0, residual_rows=0,
            frames=[{"sequence": 1, "event_id": "e" * 32, "action": "HOLD",
                     "stored": False, "accepted": 0, "committed": 0,
                     "rules": [], "beat": False, "receiver_ns": None}],
            not_stored=[["e" * 32, "save_failure"]])
        held = self.held_for(record, "wrong_attempt")
        self.assertFalse(held["refused_peer_binding"])
        record["not_stored"] = [["e" * 32, "peer_binding"]]
        held = self.held_for(record, "wrong_attempt")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))

    def test_partial_frame_is_a_framing_refusal(self):
        record = _no_grant_record(
            variant="partial_frame", script="partial_frame",
            receiver_reason="truncated",
            durable_rows=0, committed_rows=0, residual_rows=0,
            frames=[], seal={"action": "HOLD", "supervisor_ns": 500,
                             "sealed_complete": False, "reason": "truncated",
                             "receiver_ns": 495})
        held = self.held_for(record, "partial_frame")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))
        record["receiver_reason"] = "free text"
        self.assertFalse(self.held_for(record, "partial_frame")
                         ["framing_refused"])

    def test_critical_replay_keeps_one_row_and_one_ack(self):
        record = _no_grant_record(
            variant="critical_replay", script="critical_sequence",
            injections={"fail_appends": 2},
            correlated_storage_faults=2,
            durable_rows=1, committed_rows=1, residual_rows=1,
            receiver_reason="stopped",
            ack={"receiver_sends": 1, "worker_receipts": 1},
            frames=[{"sequence": 1, "event_id": "e" * 32, "action": "HOLD",
                     "stored": False, "accepted": 0, "committed": 0,
                     "rules": [], "beat": False, "receiver_ns": None},
                    {"sequence": 2, "event_id": "e" * 32,
                     "action": exit_probe.STOP, "stored": False,
                     "accepted": 0, "committed": 0, "rules": [],
                     "beat": False, "receiver_ns": None},
                    {"sequence": 3, "event_id": "e" * 32,
                     "action": exit_probe.STOP, "stored": True,
                     "accepted": 1, "committed": 1, "rules": [],
                     "beat": False, "receiver_ns": 490}],
            not_stored=[["e" * 32, "save_failure"], ["e" * 32, "save_failure"]],
            seal={"action": exit_probe.STOP, "sealed_complete": True,
                  "reason": "stopped", "receiver_ns": 495,
                  "supervisor_ns": 500})
        held = self.held_for(record, "critical_replay")
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))
        bad_frames = [dict(f) for f in record["frames"]]
        bad_frames[1]["action"] = "HOLD"
        record["frames"] = bad_frames
        self.assertFalse(self.held_for(record, "critical_replay")
                         ["faults_two_stored_one"])


class ProbeLiveTrial(unittest.TestCase):
    """One bounded live trial per variant, in a private directory."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="q3cexit-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        if len(str(self.root)) + 40 > protocol.MAX_SOCKET_PATH_BYTES:
            self.skipTest(f"the temporary directory is too deep for a "
                          f"{protocol.MAX_SOCKET_PATH_BYTES}-byte sun_path")

    def trial(self, name):
        variant = exit_probe.VARIANTS_BY_NAME[name]
        run_dir = self.root / name
        record, problem = exit_probe.run_trial(variant, run_dir)
        self.assertIsNone(problem, problem)
        self.assertIsNotNone(record)
        held = exit_probe.invariants(record, variant)
        failed = sorted(key for key, ok in held.items() if not ok)
        self.assertFalse(failed, f"{name}: {failed}")
        return record, held

    def test_paired_exit_exits_before_permission(self):
        record, held = self.trial("paired_exit")
        self.assertTrue(held["exit_witness"])
        self.assertIs(record["contradiction"], False)
        self.assertEqual(record["residual_rows"], 1)
        self.assertIsNotNone(record["barrier"]["permission_ns"])
        self.assertIsNotNone(record["barrier"]["append_return"])

    def test_paired_alive_is_cancelled_past_deadline(self):
        record, held = self.trial("paired_alive")
        self.assertTrue(held["alive_past_deadline"])
        self.assertIsNone(record["barrier"]["permission_ns"])
        self.assertIsNone(record["barrier"]["append_return"])
        self.assertEqual(record["residual_rows"], 0)
        self.assertEqual(record["not_stored"][0][1], "save_failure")

    def test_contradictory_report_stays_flagged(self):
        record, held = self.trial("contradictory_report")
        self.assertTrue(held["contradiction_flagged"])
        self.assertIs(record["contradiction"], True)
        self.assertEqual(record["quiescence"]["completed"], 1)
        self.assertEqual(record["ack"], {"receiver_sends": 0,
                                         "worker_receipts": 0})

    def test_partial_frame_is_refused_as_framing(self):
        record, held = self.trial("partial_frame")
        self.assertIn(record["receiver_reason"], ("invalid_frame", "truncated"))
        self.assertEqual(record["residual_rows"], 0)
        self.assertEqual(record["frames"], [])

    def test_lost_ack_stays_unknown(self):
        record, held = self.trial("lost_ack")
        self.assertEqual(record["durable_rows"], 1)
        self.assertEqual(record["ack"], {"receiver_sends": 0,
                                         "worker_receipts": 0})
        self.assertIsNone(record["seal"])
        self.assertEqual(record["children"][1]["exit_code"], 1)

    def test_wrong_attempt_never_binds(self):
        record, held = self.trial("wrong_attempt")
        self.assertEqual(record["not_stored"][0][1], "peer_binding")
        self.assertEqual(record["residual_rows"], 0)
        self.assertFalse(record["grant"]["granted"])

    def test_critical_replay_keeps_one_row(self):
        record, held = self.trial("critical_replay")
        self.assertEqual(record["residual_rows"], 1)
        self.assertEqual(record["ack"], {"receiver_sends": 1,
                                         "worker_receipts": 1})
        self.assertTrue(held["seal_stop_complete"])
