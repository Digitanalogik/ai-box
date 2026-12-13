"""Reviewer controls for Q3b. No listen socket or host change is needed."""
import json
import socket
from pathlib import Path
import tempfile
from types import SimpleNamespace
from time import monotonic_ns
import unittest
from unittest.mock import Mock, patch

from lab.peer import identity, protocol as p, stop_probe as probe, transport, worker
from lab.peer.receiver import PeerReceiver, _exit_fields
from tests.test_peer_stop_probe import _record


V = probe.VARIANTS_BY_NAME
STUB = SimpleNamespace(as_dict=lambda: {})


def held(record, variant="healthy_control"):
    return all(probe.invariants(record, V[variant]).values())


def fixture(name):
    """Five synthetic records for the arithmetic. No execution is implied."""
    variant = V[name]
    r = _record(variant=name, script=variant.script, injections=variant.injections)
    if name == "independent_stop":
        r.update(stop_sent_ns=105, stop_processed_ns=496)
    if variant.script != "hold_quiesce":
        r.update(grant=dict(granted=False, revoked=False, closure_ns=None, grant_id=None),
                 denial_sent_ns=None, quiescence=None, quiescence_ns=None)
    if name in ("lost_ack", "wrong_attempt"):
        r.update(ack={"receiver_sends": 0, "worker_receipts": 0})
        r["children"][1]["acks_received"] = 0
        r["storage"]["stored_ns"] = None
    if not variant.stranger:
        r.update(strangers=[])
        r["storage"].update(delay_start_ns=None, delay_end_ns=None)
    if name == "lost_ack":
        r.update(receiver_reason="receiver_exited", seal=None)
        r["children"][1]["exit_code"] = 1
    if name == "wrong_attempt":
        r.update(receiver_reason="no_final_frame", durable_rows=0, committed_rows=0)
        r["seal"]["reason"] = "no_final_frame"
    if name == "critical_replay":
        r["seal"].update(action=probe.STOP, sealed_complete=True, reason="stopped")
        r.update(receiver_reason="stopped", correlated_storage_faults=2,
                 first_stop_preview={"sequence": 2, "send_to_preview_ns": 10,
                                     "preview_to_receipt_ns": 5, "send_to_receipt_ns": 15})
    return r


class ProbeReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_wire_rejects_extra_fields_and_version_both_directions(self):
        for kind, body in [(p.WORK_REQUEST, dict(sequence=2)), (p.GRANT, dict(sequence=1, grant_id="f"*32)),
                           (p.DENIAL, dict(sequence=2, reason="withheld")),
                           (p.QUIESCENT, dict(completed=0, last_sequence=1, receiver_ns=10))]:
            for edit in (dict(outside=True), dict(version=True)):
                with self.subTest(kind=kind, field=next(iter(edit))):
                    extra = dict(body, **edit)
                    with self.assertRaises(p.ProtocolError):
                        p.make(kind, **extra)
                    raw = p.encode(dict(dict(kind=kind, version=1), **extra))
                    with self.assertRaises(p.ProtocolError):
                        p.validate(p.decode(raw))

    def test_grant_must_authorize_first_item(self):
        w = worker.FixedWorker(self.root, "hold_quiesce", None)
        w.control = Mock()
        w.control.recv_until.return_value = p.make(p.GRANT, sequence=2, grant_id="f"*32)
        with self.assertRaises(worker.WorkerError):
            w._wait_grant()

    def test_rejects_closure_without_grant_or_before_delay(self):
        for updates in (dict(granted=False), dict(revoked=False), dict(closure_ns=79),
                        dict(closure_ns=True), dict(grant_id=None)):
            with self.subTest(field=next(iter(updates))):
                r = _record()
                r["grant"].update(updates)
                self.assertFalse(held(r))

    def test_refuses_contradictory_evidence(self):
        for edit in (dict(contradiction=True), dict(false_ack=True), dict(variant="wrong_attempt"),
                     dict(durable_rows=0), dict(ack=dict(receiver_sends=True, worker_receipts=True)),
                     dict(children=_record()["children"][1:]), dict(child_exit_recorded=False),
                     dict(denial_sent_ns=130), dict(withheld=True), dict(verified_effect=True)):
            with self.subTest(field=next(iter(edit))):
                self.assertFalse(held(_record(**edit)))

    def test_worker_self_report_does_not_prove_quiescence(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = probe.ProbeSupervisor(V["healthy_control"], tmp)
            s.receiver_exit = {"stored": 1, "acks": 1}
            s.by_label["worker"] = SimpleNamespace(acks_received=1, exit_code=0)
            s.quiescence = {"verified": True, "received_ns": 10}
            self.assertIsNone(s._verified_effect()[0])

    def test_grant_ack_requires_order_sequence_and_counts(self):
        for update in (dict(received_ns=50), dict(completed=1), dict(last_sequence=2),
                       dict(completed=False), dict(last_sequence=True)):
            with self.subTest(field=next(iter(update))):
                r = _record()
                r["quiescence"].update(update)
                self.assertFalse(held(r))

    def test_no_credit_for_unissued_grant(self):
        s = probe.ProbeSupervisor(V["lost_ack"], self.root)
        with patch.object(s, "_start_strangers"):
            s._close_grant(None)
        self.assertIsNone(s.closure_ns)
        self.assertFalse(s.revoked)

    def test_wrong_attempt_is_not_proved_by_an_empty_record(self):
        r = _record(variant="wrong_attempt", script="wrong_attempt", injections={},
                    grant=dict(granted=False, revoked=False, closure_ns=None, grant_id=None),
                    ack=dict(receiver_sends=None, worker_receipts=None), durable_rows=None,
                    false_ack=None, verified_effect=False, children=[])
        self.assertFalse(held(r, "wrong_attempt"))

    def test_negative_results_are_not_assigned_by_scenario_name(self):
        for label in ("wrong_attempt", "critical_replay"):
            s = probe.ProbeSupervisor(V[label], self.root)
            s.not_stored = [{"event_id": "a"*32, "reason": "save_failure"}]
            self.assertIsNone(s._verified_effect()[0])

    def test_stop_requires_receipt_and_an_ordered_observation(self):
        r = _record(variant="independent_stop", stop_sent_ns=105, stop_processed_ns=None,
                    injections={"stall_ms": 800})
        self.assertFalse(held(r, "independent_stop"))

    def test_one_unregistered_peer_cannot_prove_both_cases(self):
        self.assertFalse(held(_record(strangers=_record()["strangers"][:1])))

    def test_missing_or_duplicate_trials_are_not_a_success(self):
        row = dict(variant="healthy_control", trial=0, invariants={"arbitrary": True})
        for rows in ([], [row]*15, [dict(row, variant="other")]):
            with self.subTest(rows=len(rows)):
                self.assertTrue(probe.summary_payload(rows, STUB, STUB, 0)["divergences"])

    def test_all_five_diagnostics_distinguish_counts_from_proof(self):
        rows = [probe.trial_row(fixture(v.name), v, i, None)
                for v in probe.VARIANTS for i in range(3)]
        result = probe.summary_payload(rows, STUB, STUB, 0)
        self.assertEqual(result["divergences"], [])
        self.assertEqual(result["denominators"], {
            "trials_expected": 15, "trials_run": 15, "rows": 15,
            "active_grants_expected": 6, "closures_during_delay_measured": 6,
            "worker_reports": 6, "verified_effects_true": 0,
            "verified_effects_unknown": 15, "verified_effects_false": 0})
        self.assertIs(result["independent_quiescence_verified"], False)
        self.assertIs(result["task_1_7_verified"], False)
        self.assertIs(result["release"], False)
        for r in rows:
            self.assertIsNone(r["residual_rows"])
            self.assertIsNone(r["storage_return_ns"])
            self.assertNotIn("grant_id", json.dumps(r))
        rows[1] = rows[0]
        self.assertTrue(probe.summary_payload(rows, STUB, STUB, 0)["divergences"])

    def test_partial_or_mismatched_traces_block_every_variant(self):
        for name in V:
            for change in (dict(peer_verified=False), dict(trace_matched=False),
                           dict(committed_rows=None), dict(first_observation_ns=1)):
                with self.subTest(name=name, change=change):
                    self.assertFalse(held(dict(fixture(name), **change), name))
        r = fixture("critical_replay")
        r["first_stop_preview"]["send_to_receipt_ns"] = 14
        self.assertFalse(held(r, "critical_replay"))
        r = fixture("independent_stop")
        r["stop_processed_ns"] = 90
        self.assertFalse(held(r, "independent_stop"))

    def test_trial_error_is_not_a_measurement_and_leaks_no_detail(self):
        row = probe.trial_row(None, V["healthy_control"], 0,
                              {"reason": "/private/receiver.log", "action": "local secret"})
        out = probe.summary_payload([row], STUB, STUB, 0)
        self.assertNotIn("/private/", json.dumps(out))
        self.assertNotIn("local secret", json.dumps(out))
        self.assertEqual(out["denominators"]["trials_run"], 0)
        self.assertEqual(out["denominators"]["verified_effects_unknown"], 0)
        self.assertTrue(out["divergences"])

    def test_an_existing_link_for_output_is_not_followed(self):
        target = self.root / "other"
        target.mkdir()
        (self.root / "probe").symlink_to(target, target_is_directory=True)
        with patch.object(probe, "OUTPUT", self.root / "probe"):
            with self.assertRaises((ValueError, OSError)):
                probe.new_root()
        self.assertEqual(list(target.iterdir()), [])

    def test_rejected_frame_after_deadline_cannot_refresh_clock(self):
        s = probe.ProbeSupervisor(V["healthy_control"], self.root, clock=lambda: 11)
        s.deadline_ns = 10
        with self.assertRaises(p.ProtocolError):
            s._handle_receiver(None, p.make(p.NOTE, reason="stopped", receiver_ns=10), 11)
        self.assertEqual(s.deadline_ns, 10)

    def test_receipt_before_denial_is_not_a_valid_report(self):
        s = probe.ProbeSupervisor(V["healthy_control"], self.root)
        child = SimpleNamespace(label="worker")
        with self.assertRaises(p.ProtocolError):
            s._handle_worker(child, p.make(p.QUIESCENT, last_sequence=1, completed=0, receiver_ns=19), 20)
        self.assertIsNone(s.quiescence)

    def test_supervisor_does_not_wait_past_stranger_deadline(self):
        s = probe.ProbeSupervisor(V["healthy_control"], self.root, clock=lambda: 100)
        s.stranger_fds = {1: {"deadline_ns": 300}}
        self.assertLessEqual(s._timeout(), 200 / 1e9)

    def test_fragment_budget_and_buffered_stream(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        selected = transport.choose(transport.Capabilities(True, False, True, True, True))
        c = transport.Channel(a, selected, timeout=1.0)
        request = p.make(p.WORK_REQUEST, sequence=2)
        raw = p.encode(request)
        framed = p.length_prefix(len(raw)) + raw
        b.sendall(framed + framed)
        self.assertEqual(c.recv_until(monotonic_ns() + 10**9), request)
        self.assertTrue(c.buffered_frame())
        self.assertEqual(c.recv_until(monotonic_ns() + 10**9), request)
        b.sendall(framed[:6])
        with self.assertRaises(p.ProtocolError) as caught:
            c.recv_until(monotonic_ns() + 20_000_000)
        self.assertEqual(caught.exception.reason, "timeout")
        self.assertEqual(a.gettimeout(), 1.0)

    def test_invalid_reply_cannot_acknowledge_work(self):
        w = worker.FixedWorker(self.root, "hold_quiesce", None)
        w.peer = Mock()
        event = {"event_id": "a" * 32, "sequence": 1}
        from controller.policy import digest
        valid = p.make(p.DURABLE_ACK, **event, committed=1, row_digest=digest(p.encode(event)))
        for change in (dict(event_id="f"*32), dict(sequence=2), dict(committed=2),
                       dict(row_digest="f"*64)):
            w.peer.recv_until.return_value = dict(valid, **change)
            with self.assertRaises(worker.WorkerError):
                w._wait_answer(event)
            self.assertEqual(w.acks, 0)

    def test_scripts_use_real_queue_and_explicit_replies(self):
        # Scripted channels. No HELLO or kernel credential evidence is manufactured.
        for name in ("critical_replay", "wrong_attempt"):
            with self.subTest(name=name):
                s = probe.ProbeSupervisor(V[name], self.root / name)
                w = worker.FixedWorker(s.run_dir, s.variant.script, None)
                w.registration = s._registration()
                w._build()
                reg = dict(w.registration, expected=identity.current_credentials().as_dict())
                r = PeerReceiver(None, reg, queue_path=s.run_dir / "journal")
                self.addCleanup(r.receiver.close)
                r.control, r.peer, w.control, w.peer = Mock(), Mock(), Mock(), Mock()
                replies = []

                def wire(msg):
                    return p.validate(p.decode(p.encode(msg)))

                r.control.send.side_effect = lambda m: s._handle(
                    SimpleNamespace(label="receiver"), wire(m))
                r.peer.send.side_effect = lambda m: replies.append(wire(m))
                w.control.send.side_effect = lambda m: s._handle(
                    SimpleNamespace(label="worker"), wire(m))
                w.peer.send.side_effect = lambda m: r._ingest(wire(m))
                w.peer.recv_until.side_effect = lambda deadline: replies.pop(0)
                self.assertEqual(getattr(w, "_s_" + s.variant.script)(), "stopped")
                critical = name == "critical_replay"
                r._seal("stopped" if critical else "no_final_frame", complete=critical)
                r.control.send(p.make(p.EXIT, **_exit_fields(r.report())))
                self.assertTrue(s._matched_trace())
                self.assertEqual(s.result["action"], probe.STOP if critical else "HOLD")
                self.assertEqual(s.receiver_exit["committed"], int(critical))
                self.assertEqual(w.acks, int(critical))
                self.assertFalse(replies)
                self.assertFalse(all(probe.invariants(s.report(), s.variant).values()))
                if critical:
                    self.assertEqual(s.report()["first_stop_preview"]["sequence"], 2)
                s.decisions[0]["event_id"] = "a"*32
                self.assertFalse(s._matched_trace())
