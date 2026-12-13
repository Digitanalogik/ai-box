"""Bounded live subprocess runs of the allowlisted peer cases.

Every case is resolved by name from the fixed allowlist, runs in its own
private temporary directory and is judged against scenarios.expect. Nothing
here approves a release: each report must carry release=False, a negative case
must never admit, and a child is only ever signalled through the handle this
supervisor spawned.

The repetitions are the card's minimum evidence: one run of every case plus ten
successful separate-process repetitions of the expected child. The liveness
cases additionally drive the persistent HostGate owner: real owner processes
that provision one version-2 state directory, reopen it, die without closing
and are reconciled explicitly. Their expectation keys are compared here like
any other, and an owner that reported nothing is a gap, never a zero.

Synthetic data only: no privileges, no network, no real credentials.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from lab.peer import liveness, protocol, scenarios, supervisor
from tests.test_peer_protocol import (COMPARABLE_EXPECTATIONS,
                                      OWNER_STAGE_EXPECTATIONS,
                                      PENDING_OWNER_EXPECTATIONS)

# Chronological order of the stamps one run can carry. ``withheld_ns`` is not
# part of the chain: it is set when a monotonic deadline passes, which can be
# after the last frame the departing receiver still managed to send.
STAMP_ORDER = ("prepared_ns", "ready_ns", "registered_ns", "started_ns",
               "first_observation_ns", "stall_entered_ns", "stop_sent_ns",
               "result_ns", "receiver_exit_ns")


class PeerSupervisor(unittest.TestCase):
    """One private directory per run; every verdict comes from the report."""

    # Report fields every run must carry, measured or explicitly null. A field
    # that is missing is a gap, never an implicit zero.
    REQUIRED = frozenset({
        "accepted", "acks", "action", "admission", "attempt", "blocked",
        "capabilities", "case", "child_exit_recorded", "child_terminated",
        "child_watch", "children", "committed", "correlated_storage_faults",
        "different_pid", "drain_host", "expect", "expected_pid",
        "extra_liveness_credit", "false_ack", "family", "frames", "gap_visible",
        "identity_verified", "injections", "messages", "not_stored",
        "observed_pid", "observed_uid", "phase", "receiver_reason",
        "receiver_stored_rows", "release", "residual_rows", "rules", "run_id",
        "runtime", "same_uid", "sealed_complete", "sent_ns", "source",
        "source_epoch", "stage", "stamps", "stop_before_storage_possible",
        "stop_reason", "stop_visible", "storage_ack_mismatch", "stored_rows",
        "supervisor_action", "terminal_reason", "transport", "unique_rows",
        "violation", "withheld", "owner_error", "owner_runs", "owner_stage",
    })

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="q3peer-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        # A pathname socket is bounded by the kernel, not by this test.
        if len(str(self.root)) + 40 > protocol.MAX_SOCKET_PATH_BYTES:
            self.skipTest(f"the temporary directory is too deep for a "
                          f"{protocol.MAX_SOCKET_PATH_BYTES}-byte sun_path")

    def run_case(self, name):
        """Resolve one allowlisted case by name and run it in a fresh directory."""
        run_dir = self.root / name
        if run_dir.exists():
            shutil.rmtree(run_dir)
        report = supervisor.run_case(name, run_dir)
        self.judge(report)
        return report, run_dir

    def judge(self, report):
        """Hold one report to its allowlisted expectation. No silent passes."""
        name = report["case"]
        case = scenarios.BY_NAME[name]
        for key in sorted(self.REQUIRED):
            self.assertIn(key, report, f"{name}: {key} is not reported")
        self.assertEqual(report["case"], name)
        self.assertEqual(report["family"], case.family)
        self.assertEqual(report["expect"], dict(case.expect))
        self.assertIs(report["release"], False, f"{name}: a release was approved")
        self.assertFalse(set(case.expect) & PENDING_OWNER_EXPECTATIONS,
                         f"{name}: an expectation is still unmeasured")
        self.assertFalse(report["extra_liveness_credit"], f"{name}: extra liveness credit")
        # Draining the host gate is the safe direction and is reported as
        # measured; approving a release is not, and no case does that here.
        self.assertIn(report["child_watch"], ("pidfd", "bounded_join"), name)
        self.assertIn(report["transport"]["kind"], ("seqpacket", "stream"), name)

        reasons = set(reason for _, reason in report["not_stored"])
        for key in ("violation", "receiver_reason", "terminal_reason"):
            if report[key]:
                reasons.add(report[key])
        for reason in sorted(reasons):
            self.assertIn(reason, protocol.NOTE_REASONS, f"{name}: unknown reason {reason}")
        if report["admission"] == "closed":
            self.assertTrue(reasons, f"{name}: a closed admission named no refusal")
        # A case may name more than one acceptable refusal. At least one has to
        # have appeared; every reason that did is core vocabulary.
        want = set(case.expect.get("reasons", ()))
        if want:
            self.assertTrue(want & reasons, f"{name}: none of {sorted(want)} was observed")
        if report["blocked"] is not None:
            # Nothing ran. The blocked capability is reported and the run stays
            # closed; the expectations of a run that never started are not
            # compared, and no child was spawned to acknowledge.
            self.assertEqual(report["phase"], "prepared", name)
            self.assertEqual(report["stop_reason"], "blocked_capability", name)
            self.assertEqual(report["admission"], "closed", name)
            self.assertEqual(report["children"], [], name)
            self.assertIsNone(report["run_id"], name)
        else:
            for key, expected in sorted(case.expect.items()):
                if key == "reasons":
                    continue
                self.assertIn(key, COMPARABLE_EXPECTATIONS,
                              f"{name}.{key} is neither comparable nor pending")
                self.assertIn(key, report, f"{name}: {key} was never measured")
                self.assertEqual(report[key], expected, f"{name}: {key} diverges")

        # Admission opens only for a clean, sealed, unheld, gap-free run.
        if report["admission"] == "open":
            self.assertTrue(report["sealed_complete"], f"{name}: open without a seal")
            self.assertFalse(report["withheld"], f"{name}: open while withheld")
            self.assertFalse(report["gap_visible"], f"{name}: open with a visible gap")
            self.assertFalse(report["stop_visible"], f"{name}: open with a visible stop")
        else:
            self.assertEqual(report["admission"], "closed", f"{name}: unknown admission")

        # The withheld interval is measured or explicitly absent, never zero.
        self.assertEqual("withheld_ns" in report["stamps"], report["withheld"],
                         f"{name}: the withheld interval was not measured")

        # Every child this supervisor spawned had its exit acknowledged.
        for child in report["children"]:
            self.assertIn(child["script"], scenarios.SCRIPTS | {""},
                          f"{name}: a script outside the allowlist was spawned")
            self.assertIsNotNone(child["exit_code"], f"{name}: exit never acknowledged")
            self.assertIsNotNone(child["exit_ns"], f"{name}: exit never measured")

        present = [report["stamps"][key] for key in STAMP_ORDER
                   if key in report["stamps"]]
        self.assertEqual(present, sorted(present), f"{name}: stamps are not monotonic")
        return report

    # -- measured outcomes ---------------------------------------------------
    def test_expected_child_repeats_as_separate_processes(self):
        case = scenarios.BY_NAME["expected_child"]
        self.assertGreaterEqual(case.repeats, 10, "the card asks for ten repetitions")
        run_ids = []
        for index in range(case.repeats):
            with self.subTest(repetition=index + 1):
                report, run_dir = self.run_case(case.name)
                run_ids.append(report["run_id"])
                self.assertEqual(report["stage"], "peer")
                self.assertEqual(report["acks"], report["stored_rows"])
                self.assertEqual(report["unique_rows"], report["acks"])
                self.assertFalse(report["storage_ack_mismatch"])
                self.assertFalse(report["false_ack"])
                self.assertTrue(report["identity_verified"])
                journal = run_dir / "journal.jsonl"
                self.assertTrue(journal.is_file(), "the durable journal is missing")
                rows = [json.loads(line) for line
                        in journal.read_text(encoding="utf-8").splitlines()
                        if line.strip()]
                self.assertEqual(len(rows), report["stored_rows"])
                self.assertEqual(len({row["event_id"] for row in rows}),
                                 report["unique_rows"])
        self.assertEqual(len(set(run_ids)), case.repeats,
                         "two repetitions shared one run id")

    def test_every_peer_case_matches_its_allowlisted_expectation(self):
        for name in scenarios.PEER_ONLY:
            with self.subTest(case=name):
                case = scenarios.BY_NAME[name]
                self.assertFalse(set(case.expect) & OWNER_STAGE_EXPECTATIONS,
                                 f"{name} claims a measurement of the owner stage")
                report, _ = self.run_case(name)
                self.assertEqual(report["stage"], "peer")
                self.assertFalse(report["owner_stage"],
                                 f"{name}: a peer case ran an owner stage")
                self.assertEqual(report["owner_runs"], [],
                                 f"{name}: a peer case spawned an owner")
                if case.expect.get("admission") == "closed":
                    # A refusal is visible as a gap, never a silent non-event.
                    self.assertTrue(report["gap_visible"],
                                    f"{name}: a negative case left no visible gap")

    def test_a_negative_case_names_its_refusal(self):
        report, _ = self.run_case("unexpected_eof")
        self.assertEqual(report["admission"], "closed")
        self.assertIn("unexpected_eof",
                      [reason for _, reason in report["not_stored"]]
                      + [report["violation"], report["receiver_reason"]])

    def test_every_liveness_case_is_measured_by_its_owner_stage(self):
        for name in scenarios.LIVENESS:
            with self.subTest(case=name):
                case = scenarios.BY_NAME[name]
                keys = set(case.expect) & OWNER_STAGE_EXPECTATIONS
                self.assertTrue(keys, f"{name} would be judged without its owner stage")
                report, run_dir = self.run_case(name)
                self.assertEqual(report["stage"], "liveness")
                self.assertTrue(report["owner_stage"],
                                f"{name}: the owner stage did not run")
                self.assertIsNone(report["owner_error"],
                                  f"{name}: {report['owner_error']}")
                for key in sorted(keys):
                    self.assertIn(key, report, f"{name}: {key} was never measured")
                    self.assertIsNotNone(report[key], f"{name}: {key} was not measured")
                # Every owner is a child this supervisor spawned, held by a
                # retained handle and acknowledged. An exit code is never a guess.
                self.assertTrue(report["owner_runs"], f"{name}: no owner was spawned")
                for run in report["owner_runs"]:
                    self.assertIn(run["verb"], liveness.VERBS, f"{name}: {run['verb']}")
                    self.assertIsNotNone(run["exit_code"],
                                         f"{name}: the owner exit was not acknowledged")
                    self.assertIsNotNone(run["exit_ns"],
                                         f"{name}: the owner exit was not measured")
                    self.assertIsNotNone(run["facts"],
                                         f"{name}: the owner reported no facts")
                    self.assertFalse(run["terminated"],
                                     f"{name}: an owner had to be terminated")
                # One state directory, provisioned once and reopened afterwards.
                states = list(run_dir.glob(liveness.STATE_DIRNAME + "*"))
                self.assertTrue((run_dir / liveness.STATE_DIRNAME).is_dir(),
                                f"{name}: the persistent host state is missing")
                self.assertEqual(len(states), 1,
                                 f"{name}: more than one host state directory exists")

    def test_an_old_attempt_stays_held_after_the_owner_died(self):
        report, run_dir = self.run_case("owner_death_restart")
        dead, retry, again = report["owner_runs"]
        self.assertEqual(dead["exit_code"], liveness.ABANDON_EXIT,
                         "the owner ended by closing instead of dying")
        held = dead["facts"]["run_id"]
        state = json.loads((run_dir / liveness.STATE_DIRNAME / "host-state.json")
                           .read_text(encoding="utf-8"))
        self.assertEqual(state["version"], 2)
        self.assertTrue(state["drained"], "a dead owner left the host admitted")
        self.assertIn(held, state["open"],
                      "the dead attempt was cleared instead of held")
        self.assertIn(held, state["affected"])
        self.assertIn(held, state["suspects"])
        self.assertEqual(report["admission_after_death"], "closed")
        # The residual rows are still where the durable queue put them, and
        # still belong to the attempt that died.
        rows = [json.loads(line) for line
                in (run_dir / liveness.QUEUE_NAME).read_text(encoding="utf-8")
                .splitlines() if line.strip()]
        self.assertEqual(len(rows), dead["facts"]["ingested"])
        self.assertEqual({row["run_id"] for row in rows}, {held},
                         "the residual rows no longer belong to the dead attempt")
        # The retry ran under a fresh ID and attempt, and the host stayed closed.
        self.assertNotEqual(retry["facts"]["run_id"], held)
        self.assertNotEqual(retry["facts"]["attempt"], dead["facts"]["attempt"])
        self.assertFalse(retry["facts"]["admitted"])
        self.assertTrue(again["facts"]["residual_rows"],
                        "a restart cleared the residual")
        self.assertFalse(report["release"])

    def test_a_competing_owner_is_refused_and_changes_nothing(self):
        report, run_dir = self.run_case("competing_owner")
        holder, rival = report["owner_runs"]
        self.assertTrue(report["second_owner_refused"])
        self.assertTrue(report["one_owner"])
        self.assertTrue(holder["ready"], "the holder never said it owned the lock")
        self.assertEqual(holder["exit_code"], 0)
        self.assertTrue(rival["facts"]["refused"])
        self.assertEqual(rival["facts"]["error"], "owner_lock_held")
        self.assertFalse(rival["facts"]["gate_opened"],
                         "the competitor opened the host state")
        self.assertNotEqual(rival["facts"]["run_id"], holder["facts"]["run_id"])
        self.assertEqual(len(list(run_dir.glob(liveness.STATE_DIRNAME + "*"))), 1,
                         "a competitor created a second host state")

    def test_a_retry_stores_the_identity_exactly_once(self):
        report, run_dir = self.run_case("exact_retry")
        journal = run_dir / "journal.jsonl"
        rows = [json.loads(line) for line
                in journal.read_text(encoding="utf-8").splitlines() if line.strip()]
        ids = [row["event_id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)), "a retry appended a duplicate row")
        self.assertEqual(len(ids), report["unique_rows"])
        self.assertEqual(report["acks"], report["unique_rows"])
        self.assertFalse(report["extra_liveness_credit"],
                         "a storage retry moved the watchdog beat")

    # -- refusals before anything is spawned --------------------------------
    def test_only_allowlisted_scripts_are_spawned(self):
        sup = supervisor.Supervisor(scenarios.BY_NAME["expected_child"],
                                    self.root / "allowlist")
        for script in ("shutdown", "standard; rm -rf /", "../producer", ""):
            with self.assertRaises(supervisor.SupervisorError) as caught:
                sup._spawn("producer0", script)
            self.assertEqual(caught.exception.reason, "invalid_frame", script)
        self.assertEqual(sup.children, [], "a refused script still became a child")

    def test_an_unknown_case_is_refused_before_anything_is_spawned(self):
        target = self.root / "unknown"
        with self.assertRaises(supervisor.SupervisorError) as caught:
            supervisor.run_case("not-an-allowlisted-case", target)
        self.assertEqual(caught.exception.reason, "invalid_frame")
        self.assertFalse(target.exists(), "a refused case still created its directory")

    def test_a_case_outside_the_allowlist_cannot_be_constructed(self):
        case = scenarios._case("fabricated", "positive", (("producer", "standard"),),
                               {"release": False})
        with self.assertRaises(supervisor.SupervisorError) as caught:
            supervisor.Supervisor(case, self.root / "fabricated")
        self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_a_path_the_kernel_cannot_bind_is_reported_not_worked_around(self):
        deep = self.root / ("d" * 40) / ("e" * 40) / "run"
        self.assertGreater(len(str(deep)) + len("/control.sock"),
                           protocol.MAX_SOCKET_PATH_BYTES)
        report = supervisor.run_case("expected_child", deep)
        self.judge(report)
        self.assertEqual(report["phase"], "prepared")
        self.assertEqual(report["stop_reason"], "blocked_capability")
        self.assertEqual(report["admission"], "closed")
        self.assertIs(report["release"], False)
        self.assertEqual(report["children"], [], "a blocked run still spawned children")
        blocked = report["blocked"]
        self.assertEqual(blocked["feature"], "socket path")
        self.assertIn("bytes exceeds", blocked["reason"])
        self.assertTrue(blocked["action"], "a blocked capability gave no action")

    # -- resources and timings ---------------------------------------------
    def test_the_supervisor_releases_every_descriptor_it_opened(self):
        sup = supervisor.Supervisor(scenarios.BY_NAME["expected_child"],
                                    self.root / "cleanup")
        report = sup.run()
        self.judge(report)
        self.assertEqual(report["admission"], "open")
        self.assertEqual(sup.fds, {}, "a child descriptor leaked")
        self.assertEqual(sup.pidfds, {}, "a child pidfd leaked")
        self.assertIsNone(sup.listener, "the control listener leaked")
        for child in sup.children:
            self.assertIsNone(child.fd, "a child descriptor leaked")
            self.assertIsNone(child.pidfd, "a child pidfd leaked")

    def test_the_owner_stage_releases_every_descriptor_it_opened(self):
        sup = supervisor.Supervisor(scenarios.BY_NAME["competing_owner"],
                                    self.root / "owner-cleanup")
        report = sup.run()
        self.judge(report)
        self.assertTrue(report["owner_stage"], "the owner stage did not run")
        self.assertEqual(sup.fds, {}, "a peer descriptor leaked")
        self.assertEqual(sup.pidfds, {}, "a peer pidfd leaked")
        self.assertIsNone(sup.listener, "the control listener leaked")
        for run in sup.owners:
            self.assertIsNone(run.pidfd, "an owner pidfd leaked")
            self.assertIsNone(run.release, "an owner hold socket leaked")
            self.assertIsNotNone(run.exit_code, "an owner exit was never acknowledged")
        for child in sup.children:
            self.assertIsNone(child.fd, "a child descriptor leaked")
            self.assertIsNone(child.pidfd, "a child pidfd leaked")

    def test_an_interval_that_never_happened_stays_absent(self):
        report, _ = self.run_case("expected_child")
        for key in ("withheld_ns", "stop_sent_ns", "stall_entered_ns"):
            self.assertNotIn(key, report["stamps"],
                             f"{key} was claimed for a run that never reached it")
        self.assertEqual(sorted(report["stamps"]), sorted((
            "prepared_ns", "ready_ns", "registered_ns", "started_ns",
            "first_observation_ns", "result_ns", "receiver_exit_ns")))

    def test_a_withheld_receiver_is_measured_not_assumed(self):
        report, _ = self.run_case("unresponsive_receiver")
        self.assertTrue(report["withheld"])
        self.assertIn("withheld_ns", report["stamps"])
        self.assertEqual(report["stop_reason"], "receiver_silent")
        self.assertTrue(report["child_terminated"])
        for child in report["children"]:
            if child["terminated"]:
                self.assertLess(child["exit_code"], 0,
                                "a terminated child exited on its own")
