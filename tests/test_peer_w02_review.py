"""Review of the fixed local peer model. No pathname listeners are created."""
import json
import os
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from lab.peer import evidence, identity, liveness, protocol, scenarios, supervisor, transport
from lab.peer import __main__ as runner


class PeerReview(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.steps = iter(range(100, 10000))
        self.now = lambda: next(self.steps)

    def sup(self, name="expected_child"):
        s = supervisor.Supervisor(scenarios.BY_NAME[name], self.root / name, clock=self.now)
        s.registration = s._registration()
        s.transport = transport.Transport("seqpacket", socket.SOCK_SEQPACKET, True,
                                          False, False, "fixture")
        return s

    def clean_peer(self, s):
        s.phase = "done"
        for label, pid in (("receiver", 18), ("producer0", 19)):
            child = supervisor.Child(label, "", SimpleNamespace(pid=pid),
                                     self.root / "unused", 3, exit_code=0, exit_ns=5)
            if label == "producer0":
                child.acks_received = 1
            s.children.append(child)
            s.by_label[label] = child
        s.result = dict(action="HOLD", drain_host=False, acks=1, committed=1, accepted=1)
        s.receiver_exit = dict(verified=True, sealed_complete=True, gap_visible=False,
                               gate_drained=False, acks=1, stored=1, committed=1, accepted=1)
        s.stored = [dict(event_id="a"*32)]
        s.peer_verified = dict(matches=True)

    def test_matching_reports_keep_a_clean_control_open(self):
        s = self.sup()
        self.clean_peer(s)
        self.assertEqual(s.report()["admission"], "open")
        s.by_label["producer0"].acks_received = None
        self.assertEqual(s.report()["admission"], "closed")

    def test_owner_restarts_are_closed_even_after_a_clean_peer(self):
        s = self.sup("owner_death_restart")
        self.clean_peer(s)
        s.owner = dict(admission_after_death="closed", second_restart_residual=True)
        self.assertEqual(s.report()["admission"], "closed")

    def test_missing_owner_is_not_a_clean_close(self):
        s = self.sup("clean_close")
        self.clean_peer(s)
        self.assertEqual(s.report()["admission"], "closed")

    def test_successful_seal_does_not_override_a_stop_or_incomplete_counts(self):
        for label, value in (("supervisor_action", "STOP_AND_QUARANTINE"),
                             ("stop_reason", "timeout"), ("peer_verified", None),
                             ("stored", []), ("violation", "invalid_frame")):
            with self.subTest(label=label):
                s = self.sup()
                self.clean_peer(s)
                setattr(s, label, value)
                self.assertEqual(s.report()["admission"], "closed")

    def test_missing_state_does_not_prove_a_competing_lock(self):
        s = self.sup("competing_owner")
        owner = liveness.Owner(s.run_dir, s._owner_plan()[1], index=1)
        facts = owner.serve()
        self.assertTrue(facts["refused"])
        self.assertNotEqual(facts["error"], "owner_lock_held")

    def test_hello_must_match_kernel_credentials_and_role(self):
        for claimed_role, kernel_pid in (("producer", 101), ("receiver", 102)):
            with self.subTest(role=claimed_role):
                s = self.sup()
                s.listener = Mock()
                s.listener.accept.return_value = (Mock(), None)
                child = supervisor.Child("receiver", "", SimpleNamespace(pid=101, poll=lambda: None),
                                         self.root / "unused", 1)
                s.children.append(child)
                with patch.object(supervisor, "Channel") as mk:
                    ch = mk.return_value
                    ch.recv.return_value = dict(kind="hello", role=claimed_role, pid=101, transport="seqpacket")
                    ch.peer_credentials.return_value = identity.PeerCredentials(
                        kernel_pid, os.getuid(), os.getgid())
                    with self.assertRaises(supervisor.SupervisorError):
                        s._accept()
                    self.assertIsNone(child.fd)

    def test_stale_registration_does_not_release_producers(self):
        s = self.sup()
        s.phase = "registered"
        with self.assertRaises(supervisor.SupervisorError):
            s._handle_receiver(None, dict(kind=protocol.REGISTERED, epoch_matches=False), 12)
        self.assertNotEqual(s.phase, "producers")

    def test_no_producer_substitution_or_counting_nulls_as_measured(self):
        x = {"children": [dict(label="receiver", exit_ns=10),
                          dict(label="producer0", stop_ns=5, exit_ns=8)]}
        row = evidence.collect(x)
        self.assertIsNone(row["intervals"]["stop_to_exit_ns"])
        self.assertIn("stop_ns", row["missing"])
        d = evidence.aggregate([row], expected=1)["denominators"]
        self.assertEqual(d["child_duration_rows"], 2)
        self.assertEqual(d["child_durations_measured"], 1)

    def test_closed_channel_is_not_a_stop_command(self):
        s = self.sup()
        child = supervisor.Child("receiver", "", SimpleNamespace(poll=lambda: 0),
                                 self.root / "unused", 1)
        s._eof(child, "unexpected_eof")
        self.assertIsNone(child.stop_ns)

    def test_stop_send_failure_has_no_success_stamp(self):
        s = self.sup()
        child = supervisor.Child("receiver", "", None, self.root / "unused", 1, channel=Mock())
        child.channel.send.side_effect = OSError("synthetic")
        s._withhold_during_stall(child, 9)
        self.assertIsNone(child.stop_ns)
        self.assertNotIn("stop_sent_ns", s.stamps)
        self.assertEqual(s.admission, "closed")

    def test_a_real_request_has_its_own_stamp(self):
        s = self.sup()
        child = supervisor.Child("receiver", "", None, self.root / "unused", 1, channel=Mock())
        s._withhold_during_stall(child, 9)
        self.assertGreater(s.stamps["stop_sent_ns"], 9)
        self.assertEqual(s.stamps["stop_sent_ns"], child.stop_ns)

    def test_ack_is_not_a_storage_notification(self):
        s = self.sup()
        self.clean_peer(s)
        s.receiver_exit["acks"] = 0
        out = s.report()
        self.assertEqual(out["acks"], 0)
        self.assertEqual(out["stored_rows"], 1)
        self.assertEqual(out["admission"], "closed")

    def test_refused_rights_leave_no_descriptor(self):
        # A local socket pair tests disposal only. It cannot verify a connecting process.
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        t = self.sup().transport
        count = lambda: len(os.listdir("/proc/self/fd"))
        before = count()
        transport.Channel(a, t).send_with_descriptor(b"sample", a.fileno())
        with self.assertRaises(protocol.ProtocolError):
            transport.Channel(b, t).recv()
        self.assertEqual(count(), before)

    def test_invalid_kind_is_a_protocol_refusal(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.decode(json.dumps(dict(version=1, kind=[])).encode())

    def test_no_reuse_of_existing_run_directories(self):
        old = self.root / "expected_child"
        old.mkdir()
        (old / "marker").write_text("kept")
        with patch.object(runner.supervisor, "run_case", side_effect=ValueError("unused")) as run:
            _, error = runner.run_one("expected_child", old, self.root)
            self.assertIsNotNone(error)
            run.assert_not_called()
        self.assertEqual((old / "marker").read_text(), "kept")

    def test_a_missing_nullable_expectation_is_a_divergence(self):
        case = SimpleNamespace(expect={"action": None})
        self.assertTrue(runner.divergences(case, {}))

    def test_bad_ack_is_not_a_producer_receipt(self):
        from lab.peer.producer import ProducerError, SyntheticProducer
        from controller.policy import digest
        s = self.sup()
        for key in ("sequence", "committed", "row_digest", "event_id"):
            producer = SyntheticProducer(s.run_dir, "standard", s.transport)
            producer.registration = s.registration
            producer.control = Mock()
            producer.peer = Mock()
            producer._build()
            record = producer._record("source_ready", 1)
            reply = protocol.make(protocol.DURABLE_ACK, sequence=1, committed=1,
                                  event_id=record["event_id"], row_digest=digest(protocol.encode(record)))
            reply[key] = 2 if type(reply[key]) is int else "0" * len(reply[key])
            producer.peer.recv.return_value = reply
            with self.subTest(key=key), self.assertRaises(ProducerError):
                producer._send(record)
            self.assertEqual(producer.acks, 0)

    def test_the_first_decision_and_the_first_stop_are_distinct(self):
        row = evidence.collect({
            "frames": [{"sequence": 1, "receiver_ns": 10, "action": "HOLD"},
                       {"sequence": 2, "receiver_ns": 20, "action": "STOP_AND_QUARANTINE"}],
            "messages": [{"received": "decision", "sequence": 1, "supervisor_ns": 11},
                         {"received": "decision", "sequence": 2, "supervisor_ns": 23}],
            "sent_ns": {1: 5, 2: 12}})
        self.assertEqual(row["first_decision_sequence"], 1)
        self.assertEqual(row["intervals"]["decision_to_receipt_ns"], 1)
        self.assertEqual(row["first_stop_preview"], {
            "sequence": 2, "send_to_preview_ns": 8, "preview_to_receipt_ns": 3,
            "send_to_receipt_ns": 11})

    def test_single_process_cannot_attest_ipc(self):
        from tests.test_peer_evidence import report
        self.assertFalse(evidence.real_ipc(report(children=[
            {"label": "receiver", "pid": 42, "exit_ns": 10}])))

    def test_scripted_messages_match_the_real_queue_and_producer(self):
        """Pure message plumbing, never a successful IPC observation."""
        from lab.peer.producer import SyntheticProducer
        from lab.peer.receiver import PeerReceiver, _exit_fields
        for name, script, action, rows in (("expected_child", "standard", "HOLD", 3),
                                           ("exact_retry", "retry", "HOLD", 3),
                                           ("critical_storage_fault", "critical",
                                            "STOP_AND_QUARANTINE", 1)):
            with self.subTest(name=name):
                s = self.sup(name)
                producer = SyntheticProducer(s.run_dir, script, s.transport)
                producer.registration = s.registration
                producer._build()
                reg = dict(s.registration, expected=identity.current_credentials().as_dict())
                receiver = PeerReceiver(None, reg, queue_path=s.run_dir / "journal")
                self.addCleanup(receiver.receiver.close)
                receiver.control = Mock()
                receiver.peer = Mock()
                receiver.verified = True
                answers = []

                def wire(frame):
                    return protocol.validate(protocol.decode(protocol.encode(frame)))

                receiver.control.send.side_effect = lambda msg: s._handle_receiver(
                    None, wire(msg), self.now())
                receiver.peer.send.side_effect = lambda msg: answers.append(wire(msg))
                producer.peer = Mock()
                producer.control = Mock()
                producer.peer.recv.side_effect = lambda: answers.pop(0)
                producer.peer.send.side_effect = lambda msg: receiver._ingest(wire(msg))
                getattr(producer, "_s_" + script)()
                receiver._seal("stopped", complete=True)
                receiver.gate_drained = receiver.receiver.gate.drained
                s._handle_receiver(None, wire(protocol.make(
                    protocol.EXIT, **_exit_fields(receiver.report()))), self.now())
                self.assertEqual(s.result["action"], action)
                self.assertEqual(producer.acks, rows)
                self.assertEqual(s.receiver_exit["acks"], rows)
                self.assertEqual(s.receiver_exit["committed"], rows)
                self.assertEqual(len(s.stored), rows)
                self.assertFalse(evidence.real_ipc(s.report()))
                self.assertFalse(answers)

    def test_control_hello_and_registration_bind_a_live_producer(self):
        s = self.sup()
        s.listener = Mock()
        s.listener.accept.return_value = (Mock(), None)
        child = supervisor.Child("producer0", "standard", SimpleNamespace(pid=102, poll=lambda: None),
                                 self.root / "unused", 1)
        s.children.append(child)
        with patch.object(supervisor, "Channel") as mk:
            ch = mk.return_value
            ch.recv.return_value = protocol.make(protocol.HELLO, role="producer",
                                                transport="seqpacket", pid=102)
            ch.peer_credentials.return_value = identity.PeerCredentials(102, os.getuid(), os.getgid())
            s._accept()
            self.assertFalse(child.started)
            s.phase = "registered"
            fields = {k: s.registration[k] for k in ("run_id", "attempt", "source", "source_epoch")}
            msg = protocol.make(protocol.REGISTERED, epoch_matches=True, **fields)
            with self.assertRaises(supervisor.SupervisorError):
                s._handle_receiver(None, dict(msg, attempt=2), 8)
            self.assertFalse(child.started)
            s._handle_receiver(None, msg, 9)
            self.assertEqual(s.phase, "running")
            self.assertTrue(child.started)
            self.assertEqual(ch.send.call_args.args[0]["kind"], protocol.START)

    def test_ambiguous_retry_does_not_inherit_the_first_receipt(self):
        row = evidence.collect({
            "frames": [{"sequence": 1, "receiver_ns": 10, "action": "HOLD"},
                       {"sequence": 1, "receiver_ns": 20, "action": "STOP_AND_QUARANTINE"}],
            "messages": [{"received": "decision", "sequence": 1, "supervisor_ns": 11},
                         {"received": "decision", "sequence": 1, "supervisor_ns": 23}],
            "sent_ns": {1: 5}})
        self.assertIsNone(row["first_stop_preview"])

    def test_an_earlier_clock_contradiction_survives_a_retry(self):
        self.assertIs(evidence.producer_stamps_comparable({
            "sent_ns": {1: 20},
            "messages": [{"received": "note", "sequence": 1, "supervisor_ns": 10},
                         {"received": "note", "sequence": 1, "supervisor_ns": 40}]}), False)
