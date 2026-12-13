"""The sanitized evidence of a lab run and its no-argument runner (Q3 commit 3).

Nothing here spawns a lab process except one bounded case: the evidence module
reads the report a supervisor produced, so a synthetic report is a deterministic
input, and the runner is checked for the contract that makes its output
trustworthy rather than for how fast a lab is. A measurement that was never
taken must stay missing and be named, a case that did not run must never become
a pass, and a blocked OS feature must make the runner exit nonzero with an
actionable reason instead of being worked around.

Synthetic data only: no privileges, no network, no real credentials.
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.peer import __main__ as runner
from lab.peer import evidence, protocol, scenarios, transport


def report(**overrides):
    """One report shape with hand-written stamps and no record content.

    The integers here are invented on purpose: this module is tested on what a
    report looks like, not on how fast a lab happens to be, so nothing below
    depends on a machine or on a scheduling decision.
    """
    base = {"case": "expected_child", "family": "positive", "stage": "peer",
            "blocked": None, "release": False, "admission": "open",
            "child_watch": "pidfd", "observed_pid": 4242, "observed_uid": 1000,
            "stop_before_storage_possible": None, "stop_visible": False,
            "supervisor_action": None, "withheld": False,
            "transport": {"kind": "seqpacket", "peercred": True,
                          "length_prefix": False, "downgraded": False,
                          "reason": "SOCK_SEQPACKET preserves boundaries"},
            "capabilities": {"linux": True, "seqpacket": True, "stream": True,
                             "peercred": True, "ancillary": True, "notes": []},
            "stamps": {"started_ns": 1000, "first_observation_ns": 2000,
                       "stall_entered_ns": None},
            # Both key forms, because a JSON round trip turns integers into
            # strings and a reader must not have to care which one it got.
            "sent_ns": {1: 1500, "2": 1700},
            "frames": [{"sequence": 1, "receiver_ns": 3000}],
            "messages": [{"received": protocol.DECISION, "sequence": 1,
                          "supervisor_ns": 3100},
                         {"received": protocol.NOTE, "sequence": 1,
                          "supervisor_ns": 1900},
                         {"received": protocol.NOTE, "sequence": 2,
                          "supervisor_ns": 2100}],
            "children": [{"label": "receiver", "pid": 4242, "stop_ns": 4000,
                          "exit_ns": 5000, "hello_verified": True},
                         {"label": "producer0", "pid": 4243, "stop_ns": None,
                          "exit_ns": 5100, "hello_verified": True}],
            "not_stored": []}
    base.update(overrides)
    return base


class StandIn:
    """The one thing ``divergences`` reads from a case: its expectations."""

    def __init__(self, expect):
        self.expect = expect


class PeerEvidence(unittest.TestCase):
    """Four intervals, each measured or named missing. Never a zero."""

    def test_every_interval_is_measured_or_named_missing(self):
        row = evidence.collect(report())
        for name in evidence.INTERVALS.values():
            self.assertIsInstance(row["intervals"][name], int)
        self.assertEqual(row["missing"], [])
        self.assertEqual(sorted(row["stages_measured"]), sorted(evidence.STAGES))
        self.assertEqual(row["child_exits"],
                         [{"label": "receiver", "stop_to_exit_ns": 1000},
                          {"label": "producer0", "stop_to_exit_ns": None}])

    def test_one_absent_stamp_breaks_exactly_one_interval(self):
        stamps = report()["stamps"]
        del stamps["first_observation_ns"]
        row = evidence.collect(report(stamps=stamps))
        self.assertIsNone(row["intervals"]["work_to_observation_ns"])
        self.assertEqual(row["missing"], ["first_observation_ns"])
        for name in ("observation_to_decision_ns", "decision_to_receipt_ns",
                     "stop_to_exit_ns"):
            self.assertIsInstance(row["intervals"][name], int)

    def test_a_pair_that_is_not_comparable_is_named_and_never_zero(self):
        # The producer's send stamp postdates the decision it was supposed to
        # precede. Both stamps are present, so the interval is missing and the
        # pair is named; clamping a negative interval to zero would invent a
        # measurement that never happened.
        row = evidence.collect(report(
            sent_ns={1: 9000},
            stamps={"started_ns": 1000, "first_observation_ns": 9500},
            frames=[{"sequence": 1, "receiver_ns": 3000}],
            messages=[{"received": protocol.DECISION, "sequence": 1,
                       "supervisor_ns": 3100}]))
        self.assertIsNone(row["intervals"]["observation_to_decision_ns"])
        self.assertIn("producer_sent_ns", row["missing"])
        self.assertIn("decision_receiver_ns", row["missing"])
        self.assertIsInstance(row["intervals"]["work_to_observation_ns"], int)

    def test_a_report_without_measurements_yields_no_evidence(self):
        row = evidence.collect({})
        for name in evidence.INTERVALS.values():
            self.assertIsNone(row["intervals"][name])
        self.assertFalse(row["real_ipc"])
        self.assertFalse(row["kernel_credentials_observed"])
        self.assertEqual(row["missing"], sorted(
            {name for names in evidence.NEEDS.values() for name in names}))
        self.assertEqual(row["stages_measured"], [])

    def test_a_report_that_is_not_a_mapping_is_refused(self):
        for value in (None, [], "report", 0, 3.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    evidence.collect(value)

    def test_real_ipc_requires_a_real_socket_and_real_processes(self):
        broken = (("transport", {"kind": "mock", "peercred": True}),
                  ("transport", {"kind": "seqpacket", "peercred": False}),
                  ("capabilities", {"linux": False, "peercred": True}),
                  ("child_watch", "poll"), ("children", []))
        for key, value in broken:
            with self.subTest(key=key, value=value):
                self.assertFalse(evidence.real_ipc(report(**{key: value})))

    def test_the_child_watch_allowlist_is_the_two_real_mechanisms(self):
        for watch in sorted(evidence.CHILD_WATCH):
            with self.subTest(watch=watch):
                self.assertTrue(evidence.real_ipc(report(child_watch=watch)))
        for watch in ("poll", "sleep", "timer", "spin", None):
            with self.subTest(watch=watch):
                self.assertFalse(evidence.real_ipc(report(child_watch=watch)))

    def test_the_real_transports_are_the_protocol_transports(self):
        # The two sets are written in two modules, so this test ties them
        # together: a transport the protocol allows must be a real socket here
        # and a real socket here must be one the protocol allows.
        self.assertEqual(evidence.REAL_TRANSPORTS, protocol._TRANSPORTS)
        for kind in sorted(evidence.REAL_TRANSPORTS):
            with self.subTest(kind=kind):
                self.assertTrue(evidence.real_ipc(
                    report(transport={"kind": kind, "peercred": True})))

    def test_a_negative_case_still_uses_real_ipc(self):
        # Refusing an impostor is a negative outcome, not a simulated peer: the
        # evidence still came from a real socket between real processes, and
        # the credentials this case never reached are a gap of their own.
        row = evidence.collect(report(case="same_uid_impostor",
                                      family="identity",
                                      observed_pid=None, observed_uid=None,
                                      admission="closed"))
        self.assertTrue(row["real_ipc"])
        self.assertFalse(row["kernel_credentials_observed"])
        self.assertEqual(row["admission"], "closed")

    def test_the_evidence_carries_no_record_content(self):
        row = evidence.collect(report(
            frames=[{"sequence": 1, "receiver_ns": 3000, "event_id": "a" * 32}],
            not_stored=[["a" * 32, "queue_full"]]))
        text = json.dumps(row, sort_keys=True)
        self.assertNotIn("event_id", text)
        self.assertNotIn("a" * 8, text)
        self.assertNotIn("queue_full", text)

    def test_the_stop_gap_travels_with_the_evidence(self):
        row = evidence.collect(report(
            stop_before_storage_possible=False, stop_visible=True,
            supervisor_action="STOP_AND_QUARANTINE", admission="closed",
            stamps={"started_ns": 1000, "first_observation_ns": 2000,
                    "stall_entered_ns": 2500}))
        delivery = row["stop_delivery"]
        self.assertIs(delivery["stop_before_storage_possible"], False)
        self.assertEqual(delivery["gap"], evidence.STOP_DELIVERY_GAP)
        self.assertEqual(delivery["future_callback"], evidence.FUTURE_CALLBACK)
        self.assertEqual(delivery["stall_entered_ns"], 2500)
        self.assertEqual(delivery["supervisor_action"], "STOP_AND_QUARANTINE")

    def test_an_unmeasured_stop_is_not_a_negative_finding(self):
        row = evidence.collect(report())
        self.assertIsNone(row["stop_delivery"]["gap"])
        self.assertIsNone(row["stop_delivery"]["future_callback"])
        self.assertIsNone(row["stop_delivery"]["stop_before_storage_possible"])

    def test_the_cross_process_clock_is_measured_not_assumed(self):
        self.assertTrue(evidence.producer_stamps_comparable(report()))

    def test_a_receipt_before_its_send_is_reported(self):
        stale = report(sent_ns={1: 5000},
                       messages=[{"received": protocol.NOTE, "sequence": 1,
                                  "supervisor_ns": 4000}])
        self.assertFalse(evidence.producer_stamps_comparable(stale))

    def test_no_pair_means_no_conclusion(self):
        no_stamps = report(sent_ns={})
        no_notes = report(messages=[{"received": protocol.DECISION,
                                     "sequence": 1, "supervisor_ns": 3100}])
        self.assertIsNone(evidence.producer_stamps_comparable(no_stamps))
        self.assertIsNone(evidence.producer_stamps_comparable(no_notes))
        self.assertIsNone(evidence.producer_stamps_comparable({}))


class PeerAggregate(unittest.TestCase):
    """Denominators, maxima and gaps. A skipped case is never a pass."""

    def test_a_skipped_case_is_not_a_pass(self):
        skipped = [{"case": "owner_death_restart", "reason": "blocked: pidfd"}]
        summary = evidence.aggregate([evidence.collect(report())], expected=19,
                                     skipped=skipped)
        self.assertEqual(summary["cases_expected"], 19)
        self.assertEqual(summary["cases_run"], 1)
        self.assertEqual(summary["skipped"], skipped)

    def test_an_unmeasured_interval_is_not_the_zero(self):
        silent = evidence.collect(report(children=[
            {"label": "receiver", "pid": 4242, "stop_ns": None,
             "exit_ns": None}]))
        summary = evidence.aggregate([evidence.collect(report()), silent],
                                     expected=2)
        counts = summary["denominators"]["intervals_measured"]
        self.assertEqual(counts["stop_to_exit_ns"], 1)
        self.assertEqual(summary["max_intervals_ns"]["stop_to_exit_ns"], 1000)
        empty = evidence.aggregate([silent], expected=1)
        self.assertIsNone(empty["max_intervals_ns"]["stop_to_exit_ns"])
        self.assertEqual(empty["denominators"]["intervals_measured"],
                         {"decision_to_receipt_ns": 1,
                          "observation_to_decision_ns": 1,
                          "stop_to_exit_ns": 0,
                          "work_to_observation_ns": 1})
        nothing = evidence.aggregate([evidence.collect({})], expected=1)
        self.assertEqual(
            set(nothing["denominators"]["intervals_measured"].values()), {0})
        for name in evidence.INTERVALS.values():
            self.assertIsNone(nothing["max_intervals_ns"][name])

    def test_a_blocked_report_is_named_with_its_reason(self):
        blocked = {"feature": "pidfd", "reason": "no process descriptor",
                   "action": "run on a kernel with pidfd_open"}
        summary = evidence.aggregate(
            [evidence.collect(report(blocked=blocked))], expected=1)
        self.assertEqual(len(summary["blocked"]), 1)
        self.assertEqual(summary["blocked"][0]["case"], "expected_child")
        self.assertEqual(summary["blocked"][0]["blocked"], blocked)

    def test_a_real_ipc_gap_is_visible_in_the_denominator(self):
        mocked = evidence.collect(report(transport={"kind": "mock",
                                                    "peercred": False}))
        summary = evidence.aggregate([evidence.collect(report()), mocked],
                                     expected=2)
        self.assertFalse(summary["real_ipc"])
        self.assertEqual(summary["denominators"]["real_ipc_reports"], 1)
        self.assertEqual(summary["denominators"]["reports"], 2)

    def test_a_disagreeing_producer_clock_is_counted(self):
        stale = evidence.collect(report(sent_ns={1: 5000},
                                        messages=[
                                            {"received": protocol.NOTE,
                                             "sequence": 1,
                                             "supervisor_ns": 4000}]))
        summary = evidence.aggregate([evidence.collect(report()), stale],
                                     expected=2)
        counts = summary["denominators"]
        self.assertEqual(counts["producer_comparable_reports"], 1)
        self.assertEqual(counts["producer_disagreeing_reports"], 1)

    def test_missing_timings_are_counted_per_stamp(self):
        summary = evidence.aggregate([evidence.collect({})], expected=1)
        wanted = {name: 1 for name in {n for names in evidence.NEEDS.values()
                                       for n in names}}
        self.assertEqual(summary["missing_timings"], wanted)

    def test_repetitions_report_a_smaller_denominator(self):
        summary = evidence.repetitions([], expected=evidence.REPEATS)
        self.assertEqual(summary["expected"], evidence.REPEATS)
        self.assertEqual(summary["run"], 0)
        self.assertFalse(summary["real_ipc_reports"])
        for name in evidence.INTERVALS.values():
            self.assertIsNone(summary["max_intervals_ns"][name])
        full = evidence.repetitions([evidence.collect(report())],
                                    expected=evidence.REPEATS)
        self.assertEqual(full["run"], 1)
        self.assertEqual(full["real_ipc_reports"], 1)


class PeerEvidenceFile(unittest.TestCase):
    """The evidence file is private, bounded and never a guess."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="q3evidence-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_the_file_is_private_and_round_trips(self):
        target = self.root / "evidence.json"
        evidence.write(target, {"case": "expected_child", "intervals": None})
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(target.read_text()),
                         {"case": "expected_child", "intervals": None})

    def test_a_value_that_is_not_json_is_an_error_not_a_guess(self):
        target = self.root / "bad.json"
        with self.assertRaises(TypeError):
            evidence.write(target, {"stamp": object()})
        # Nothing was created: the failure happens before the file exists, so a
        # broken payload can not leave a half-written claim behind.
        self.assertFalse(target.exists())

    def test_an_overwrite_cannot_replace_the_previous_claim(self):
        target = self.root / "evidence.json"
        evidence.write(target, {"case": "first"})
        with self.assertRaises(FileExistsError):
            evidence.write(target, {"case": "second"})
        self.assertEqual(json.loads(target.read_text()), {"case": "first"})


class PeerRunner(unittest.TestCase):
    """The no-argument runner and the contract it holds itself to."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="q3runner-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        original = runner.OUTPUT
        self.addCleanup(setattr, runner, "OUTPUT", original)
        runner.OUTPUT = self.root / "peer"

    def test_the_exit_codes_are_distinct_and_a_block_is_never_zero(self):
        codes = (evidence.EXIT_OK, evidence.EXIT_BLOCKED,
                 evidence.EXIT_DIVERGENT, evidence.EXIT_REFUSED)
        self.assertEqual(len(set(codes)), 4)
        self.assertEqual(evidence.EXIT_OK, 0)
        for code in codes[1:]:
            self.assertNotEqual(code, 0)

    def test_the_runner_refuses_arguments_before_it_touches_the_disk(self):
        # A runner that accepted a case name would be accepting an input, and
        # the allowlist is the only input this lab has. The refusal says why.
        for argv in (["expected_child"], ["--help"], ["--", "x"]):
            with self.subTest(argv=argv):
                refused = io.StringIO()
                with contextlib.redirect_stderr(refused):
                    code = runner.main(argv)
                self.assertEqual(code, evidence.EXIT_REFUSED)
                self.assertIn("no arguments", refused.getvalue())
        self.assertFalse(runner.OUTPUT.exists())

    def test_a_blocked_capability_is_explicit_and_nonzero(self):
        # The probe is the only input: a host without kernel peer credentials
        # must be reported with an actionable reason and never worked around.
        caps = transport.Capabilities(linux=True, seqpacket=True, stream=True,
                                      peercred=False, ancillary=True,
                                      notes=("peercred: unavailable",))
        reported = io.StringIO()
        with patch.object(transport, "probe", return_value=caps):
            with contextlib.redirect_stdout(reported):
                code = runner.main([])
        self.assertEqual(code, evidence.EXIT_BLOCKED)
        # The reason is spoken, not only written: a blocked feature has to be
        # actionable without opening the file first.
        self.assertIn("blocked: SO_PEERCRED", reported.getvalue())
        self.assertIn("action:", reported.getvalue())
        written = json.loads(
            (runner.OUTPUT / runner.EVIDENCE_NAME).read_text())
        self.assertEqual(written["blocked"]["feature"], "SO_PEERCRED")
        self.assertTrue(written["blocked"]["reason"])
        self.assertTrue(written["blocked"]["action"])
        self.assertEqual(written["cases"], [])
        self.assertFalse(written["capabilities"]["peercred"])

    def test_divergences_name_every_unmet_expectation(self):
        case = scenarios.BY_NAME["expected_child"]
        met = {key: value for key, value in case.expect.items()
               if key != "reasons"}
        if "reasons" in case.expect:
            met["violation"] = case.expect["reasons"][0]
        self.assertEqual(runner.divergences(case, met), [])
        for key, value in sorted(met.items()):
            broken = dict(met)
            broken[key] = (not value) if type(value) is bool else None
            with self.subTest(key=key):
                found = runner.divergences(case, broken)
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith(f"{key}:"), found)

    def test_a_reason_expectation_needs_a_reason_that_was_observed(self):
        case = scenarios.BY_NAME["same_uid_impostor"]
        reasons = case.expect["reasons"]
        met = {"violation": reasons[0]}
        self.assertFalse([item for item in runner.divergences(case, met)
                          if item.startswith("reasons")])
        missed = {"violation": "peer_binding", "receiver_reason": "timeout"}
        self.assertTrue([item for item in runner.divergences(case, missed)
                         if item.startswith("reasons")])

    def test_a_boolean_expectation_is_not_satisfied_by_a_zero(self):
        case = StandIn({"release": False, "identity_verified": True,
                        "acks": 3, "admission": "open"})
        broken = {"release": 0, "identity_verified": 1, "acks": 3.0,
                  "admission": "open"}
        self.assertEqual(runner.divergences(case, broken),
                         ["acks: want 3 got 3.0", "identity_verified: want True got 1",
                          "release: want False got 0"])

    def test_the_contract_rejects_a_release_and_a_mock(self):
        good = {"real_ipc": True, "release": False, "blocked": None,
                "producer_stamps_comparable": True}
        self.assertTrue(all(item["held"] for item in runner.contract([good])))
        for key, value in (("real_ipc", False), ("release", True),
                           ("blocked", {"feature": "pidfd"}),
                           ("producer_stamps_comparable", False)):
            broken = dict(good)
            broken[key] = value
            with self.subTest(key=key):
                held = runner.contract([broken])
                self.assertEqual(sum(1 for item in held if item["held"]), 3)

    def test_an_empty_run_is_not_a_contract_held(self):
        # No reports at all is not a pass: the real-IPC claim needs a report.
        self.assertFalse(all(item["held"] for item in runner.contract([])))

    def test_observed_reasons_reads_the_report_not_the_assumption(self):
        seen = runner.observed_reasons({
            "not_stored": [["an-event-id", "queue_full"],
                           ["another-event-id", "save_failure"]],
            "violation": None, "receiver_reason": "stalled",
            "terminal_reason": "receiver_exited"})
        self.assertEqual(seen, {"queue_full", "save_failure", "stalled",
                                "receiver_exited"})
        self.assertEqual(runner.observed_reasons({}), set())

    def test_reruns_preserve_prior_work_and_refuse_outside_case_directories(self):
        first = runner.new_output()
        marker = first / "report.json"
        marker.write_text("{}")
        second = runner.new_output()
        self.assertNotEqual(first, second)
        self.assertTrue(second.is_dir())
        other = self.root / "other"
        other.mkdir()
        (other / "report.json").write_text("outside")
        _, error = runner.run_one("expected_child", other, second)
        self.assertIsNotNone(error)
        self.assertEqual((other / "report.json").read_text(), "outside")
        self.assertEqual(marker.read_text(), "{}")

    def test_a_blocked_case_is_a_result_and_not_a_crash(self):
        def refuse(*args, **kwargs):
            raise transport.BlockedCapability("pidfd", "no process descriptor",
                                              "run on a kernel with pidfd_open")
        with patch.object(runner.supervisor, "run_case", refuse):
            row, problem = runner.run_one("expected_child", self.root / "three",
                                          self.root)
        self.assertIsNone(row)
        self.assertEqual(problem["action"], "run on a kernel with pidfd_open")
        self.assertIn("pidfd", problem["reason"])

    def test_a_case_that_is_not_allowlisted_is_a_result_not_a_crash(self):
        row, problem = runner.run_one("not-an-allowlisted-case",
                                      self.root / "two", self.root)
        self.assertIsNone(row)
        self.assertIn("allowlisted", problem["reason"])
        self.assertFalse((self.root / "two").exists())

    def test_one_case_writes_its_report_and_its_evidence(self):
        # One bounded real run: the report and the sanitized evidence of the
        # same case must agree, and the case must not approve a release.
        row, problem = runner.run_one("expected_child", self.root / "one",
                                      self.root)
        self.assertIsNone(problem)
        self.assertEqual(row["case"], "expected_child")
        self.assertEqual(row["divergences"], [])
        self.assertTrue(row["real_ipc"])
        self.assertFalse(row["release"])
        written = json.loads(
            (self.root / "one" / runner.REPORT_NAME).read_text())
        self.assertEqual(written["case"], "expected_child")
        self.assertFalse(written["release"])
        self.assertEqual(written["admission"], row["admission"])
