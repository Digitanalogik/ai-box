"""Regression tests of the stop probe (Q3b task 1.7).

Three layers, in order of cost:

1. the lab-local wire kinds are validated strictly, in both directions;
2. the probe's judgement is a pure function of measured records, so a gap,
   a contradiction and a missing confirmation are each shown to stay a gap;
3. one bounded live trial per interesting variant proves the real IPC carries
   the same verdicts, in its own private directory, under the same clock.

Nothing here approves a release, and a child is only ever signalled through
the handle the probe spawned. Synthetic data only: no privileges, no network,
no real credentials.
"""
import tempfile
import unittest
from pathlib import Path

from lab.peer import protocol, stop_probe, worker
from lab.peer.protocol import ProtocolError


def _record(**over):
    """A fabricated trial record with every key invariants() reads."""
    base = {
        "variant": "healthy_control", "script": "hold_quiesce",
        "injections": {"stall_ms": 400}, "run_id": "a" * 32, "attempt": 1,
        "source": "sensor", "runtime": "simulation",
        "admission": "closed", "release": False, "phase": "done",
        "stop_reason": None, "violation": None, "blocked": None,
        "timer_fired": False, "withheld": False,
        "grant": {"granted": True, "grant_id": "b" * 32, "revoked": True,
                  "closure_ns": 100},
        "denial_sent_ns": 110, "quiescence": {"received_ns": 120, "completed": 0,
                                              "last_sequence": 1,
                                              "worker_ns": 115, "verified": False},
        "quiescence_ns": 120, "stop_sent_ns": None, "stop_processed_ns": None,
        "observation_sent_ns": 50, "first_observation_ns": 60,
        "storage": {"delay_start_ns": 80, "delay_end_ns": 480,
                    "stored_ns": 490},
        "ack": {"receiver_sends": 1, "worker_receipts": 1},
        "verified_effect": None, "effect_basis": {},
        "trace_matched": True, "peer_verified": True,
        "receiver_reason": "closed_by_supervisor", "committed_rows": 1,
        "contradiction": False, "durable_rows": 1, "residual_rows": None,
        "false_ack": False,
        "seal": {"action": "HOLD", "sealed_complete": False,
                 "reason": "closed_by_supervisor", "receiver_ns": 500, "supervisor_ns": 501},
        "first_stop_preview": None, "correlated_storage_faults": 0,
        "not_stored": [], "frames": [],
        "children": [{"label": "receiver", "pid": 2, "stopped": None,
                      "hello_verified": True, "exit_code": 0,
                      "terminated": False, "refused": False,
                      "started_ns": 10, "stop_ns": 495, "exit_ns": 505,
                      "acks_received": None},
                     {"label": "worker", "pid": 3, "stopped": "stopped",
                      "hello_verified": True, "exit_code": 0,
                      "terminated": False, "refused": False,
                      "started_ns": 10, "stop_ns": None, "exit_ns": 499,
                      "acks_received": 1}],
        "messages": [], "stamps": {}, "sent_ns": {"1": 50},
        "strangers": [{"kernel_pid": 9, "identity_refused_before_greeting": True,
                       "classification": "invalid_frame"},
                      {"kernel_pid": 9, "identity_refused_before_greeting": True,
                       "classification": "silent_stall"}],
        "transport": None, "capabilities": None,
        "child_watch": "pidfd", "child_exit_recorded": True,
    }
    base.update(over)
    return base


class ProbeProtocol(unittest.TestCase):
    """The new lab-local kinds validate strictly, both directions."""

    def test_positive_frames(self):
        for msg in (
                protocol.make(protocol.WORK_REQUEST, sequence=1),
                protocol.make(protocol.GRANT, sequence=1, grant_id="a" * 32),
                protocol.make(protocol.DENIAL, sequence=2, reason="withheld"),
                protocol.make(protocol.QUIESCENT, completed=0, last_sequence=1,
                              receiver_ns=7),
        ):
            self.assertEqual(protocol.validate(msg), msg)

    def test_new_kinds_are_control_plane(self):
        for kind in (protocol.WORK_REQUEST, protocol.GRANT, protocol.DENIAL,
                     protocol.QUIESCENT):
            self.assertIn(kind, protocol.KINDS)
            self.assertIn(kind, protocol.CONTROL_KINDS)

    def test_negative_frames(self):
        bad = (
            lambda: protocol.make(protocol.WORK_REQUEST),
            lambda: protocol.make(protocol.WORK_REQUEST, sequence=0),
            lambda: protocol.make(protocol.WORK_REQUEST, sequence=True),
            lambda: protocol.make(protocol.GRANT, sequence=1, grant_id="b" * 31),
            lambda: protocol.make(protocol.GRANT, sequence=1, grant_id="B" * 32),
            lambda: protocol.make(protocol.GRANT, sequence=1),
            lambda: protocol.make(protocol.DENIAL, sequence=1, reason="whatever"),
            lambda: protocol.make(protocol.DENIAL, sequence=1),
            lambda: protocol.make(protocol.QUIESCENT, completed=-1,
                                  last_sequence=1, receiver_ns=1),
            lambda: protocol.make(protocol.QUIESCENT, completed=0,
                                  last_sequence=1),
            lambda: protocol.make(protocol.QUIESCENT, completed=0,
                                  last_sequence=1, receiver_ns=True),
        )
        for make in bad:
            with self.assertRaises(ProtocolError):
                make()

    def test_unknown_kind_still_refused(self):
        with self.assertRaises(ProtocolError):
            protocol.decode(b'{"version":1,"kind":"nope"}')

    def test_worker_script_allowlist(self):
        self.assertEqual(worker.missing_scripts(), ())
        with self.assertRaises(worker.WorkerError):
            worker.FixedWorker("/nonexistent", "not_a_script", None)

    def test_probe_variant_allowlist(self):
        with self.assertRaises(ProtocolError):
            stop_probe.ProbeSupervisor("not_a_variant", "/nonexistent")


class ProbeJudgement(unittest.TestCase):
    """The verdict is a pure function of the record; a gap is never a pass."""

    def variant(self, name):
        return stop_probe.VARIANTS_BY_NAME[name]

    def test_healthy_record_holds(self):
        held = stop_probe.invariants(_record(), self.variant("healthy_control"))
        self.assertTrue(all(held.values()),
                        sorted(k for k, v in held.items() if not v))

    def test_missing_closure_is_a_gap(self):
        record = _record()
        record["grant"]["closure_ns"] = None
        held = stop_probe.invariants(record, self.variant("healthy_control"))
        self.assertFalse(held["closure_during_delay"])

    def test_closure_at_delay_end_is_not_during(self):
        record = _record()
        record["grant"]["closure_ns"] = 480
        record["storage"]["delay_end_ns"] = 480
        held = stop_probe.invariants(record, self.variant("healthy_control"))
        self.assertFalse(held["closure_during_delay"])

    def test_quiescence_after_storage_return_is_a_divergence(self):
        record = _record()
        record["quiescence_ns"] = 600
        record["quiescence"] = dict(record["quiescence"], received_ns=600)
        held = stop_probe.invariants(record, self.variant("independent_stop"))
        self.assertFalse(held["quiescence_before_delay_end"])

    def test_independent_stop_requires_the_order(self):
        record = _record(variant="independent_stop", script="hold_quiesce")
        record["stop_sent_ns"] = 105
        held = stop_probe.invariants(record, self.variant("independent_stop"))
        self.assertTrue(held["stop_during_window"])
        self.assertTrue(held["closure_order"])
        record["stop_sent_ns"] = 700  # after the window: not an independent stop
        held = stop_probe.invariants(record, self.variant("independent_stop"))
        self.assertFalse(held["stop_during_window"])
        self.assertFalse(held["closure_order"])

    def test_lost_ack_keeps_the_effect_unknown(self):
        record = _record(variant="lost_ack", script="single_then_wait",
                         receiver_reason="receiver_exited", seal=None)
        record["ack"] = {"receiver_sends": 0, "worker_receipts": 0}
        record["verified_effect"] = None
        record["children"][1]["exit_code"] = 1
        held = stop_probe.invariants(record, self.variant("lost_ack"))
        self.assertTrue(held["receipt_missing"])
        self.assertTrue(held["effect_unknown"])
        self.assertTrue(held["committed_without_ack"])
        self.assertTrue(held["false_ack_false"])
        self.assertTrue(held["worker_failed_without_receipt"])

    def test_wrong_attempt_never_acknowledges(self):
        record = _record(variant="wrong_attempt", script="wrong_attempt")
        record["grant"] = {"granted": False, "grant_id": None, "revoked": False,
                           "closure_ns": None}
        record["ack"] = {"receiver_sends": 0, "worker_receipts": 0}
        record["committed_rows"] = record["durable_rows"] = 0
        record["denial_sent_ns"] = record["quiescence"] = record["quiescence_ns"] = None
        held = stop_probe.invariants(record, self.variant("wrong_attempt"))
        self.assertTrue(held["no_ack"])
        self.assertTrue(held["no_durable"])
        self.assertTrue(held["effect_unknown"])
        self.assertTrue(held["no_closure_window"])

    def test_critical_preview_must_pair_on_sequence_two(self):
        record = _record(variant="critical_replay", script="critical_sequence")
        record["first_stop_preview"] = {"sequence": 2, "send_to_preview_ns": 5,
                                        "preview_to_receipt_ns": 6,
                                        "send_to_receipt_ns": 11}
        record["seal"] = {"action": stop_probe.STOP, "sealed_complete": True,
                          "reason": "stopped", "receiver_ns": 90, "supervisor_ns": 100}
        record["correlated_storage_faults"] = 2
        held = stop_probe.invariants(record, self.variant("critical_replay"))
        self.assertTrue(held["first_stop_preview_seq2"])
        self.assertTrue(held["preview_paired"])
        self.assertTrue(held["seal_distinct"])
        self.assertTrue(held["effect_unknown"])
        self.assertTrue(held["fault_count_two"])
        record["first_stop_preview"] = dict(record["first_stop_preview"],
                                            sequence=3)
        held = stop_probe.invariants(record, self.variant("critical_replay"))
        self.assertFalse(held["first_stop_preview_seq2"])

    def test_stranger_classification_is_bounded(self):
        record = _record()
        held = stop_probe.invariants(record, self.variant("healthy_control"))
        self.assertTrue(held["stranger_refused_before_greeting"])
        record["strangers"][0]["classification"] = "free text"
        held = stop_probe.invariants(record, self.variant("healthy_control"))
        self.assertFalse(held["stranger_refused_before_greeting"])

    def test_release_is_never_a_verdict(self):
        record = _record()
        record["release"] = True
        held = stop_probe.invariants(record, self.variant("healthy_control"))
        self.assertFalse(held["release_false"])


class ProbeLiveTrial(unittest.TestCase):
    """One bounded live trial per interesting variant, in a private directory."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="q3probe-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        if len(str(self.root)) + 40 > protocol.MAX_SOCKET_PATH_BYTES:
            self.skipTest(f"the temporary directory is too deep for a "
                          f"{protocol.MAX_SOCKET_PATH_BYTES}-byte sun_path")

    def trial(self, name):
        variant = stop_probe.VARIANTS_BY_NAME[name]
        run_dir = self.root / name
        record, problem = stop_probe.run_trial(variant, run_dir)
        self.assertIsNone(problem, problem)
        self.assertIsNotNone(record)
        held = stop_probe.invariants(record, variant)
        failed = sorted(key for key, ok in held.items() if not ok)
        self.assertFalse(failed, f"{name}: {failed}")
        return record, held

    def test_healthy_control_completes_under_closure(self):
        record, held = self.trial("healthy_control")
        self.assertTrue(held["closure_during_delay"])
        self.assertTrue(held["quiescence_before_delay_end"])
        self.assertTrue(held["worker_report"])
        self.assertIsNone(record["verified_effect"])
        self.assertEqual(record["admission"], "closed")
        self.assertIs(record["release"], False)

    def test_independent_stop_is_measured_in_order(self):
        record, held = self.trial("independent_stop")
        self.assertTrue(held["stop_during_window"])
        self.assertTrue(held["closure_order"])
        self.assertTrue(held["worker_report"])
        self.assertTrue(held["stop_processed_after_delay"])

    def test_lost_ack_stays_unknown_and_closed(self):
        record, held = self.trial("lost_ack")
        self.assertTrue(held["effect_unknown"])
        self.assertTrue(held["committed_without_ack"])
        self.assertEqual(record["admission"], "closed")
        self.assertIs(record["false_ack"], False)

    def test_critical_replay_pairs_its_first_stop_preview(self):
        record, held = self.trial("critical_replay")
        preview = record["first_stop_preview"]
        self.assertIsNotNone(preview)
        self.assertEqual(preview["sequence"], 2)
        self.assertTrue(held["seal_distinct"])
        self.assertIsNone(record["verified_effect"])
