"""Monitored startup and negative controls. Synthetic records only, no runtime."""
import copy
import unittest

from lab.vm0 import fixtures
from lab.vm0.startup import check_negative_control, check_startup, expected_session

EXPECT = {"runtime_id": fixtures.CASES["erofs"]["cid"], "endpoint": fixtures.endpoint("erofs"),
          "epoch": 2, "version_text": fixtures.VERSION_TEXT,
          "sentry_sha256": fixtures.sha("gvisor-bin/gvisor_sentry")}


def held(control="missing_listener", **edits):
    base = {"control": control, "create": {"rc": 1, "cause": "sink_connect_refused"},
            "trace_list": {"parsed": True, "sessions": []}, "start_issued": False,
            "state_after": {"exists": False, "status": "absent"}, "frames_total": 0,
            "warnings": []}
    base.update(edits)
    return base


class Startup(unittest.TestCase):
    def blocked(self, edit, reason):
        obs = fixtures.startup("erofs")
        edit(obs)
        r = check_startup(obs, EXPECT)
        self.assertEqual(r["status"], "BLOCKED")
        self.assertIn(reason, r["reasons"])

    def test_ready_only_with_every_fact(self):
        self.assertEqual(check_startup(fixtures.startup("erofs"), EXPECT), {"status": "READY", "reasons": []})
        self.assertEqual(check_startup(fixtures.startup("idle"), EXPECT)["status"], "BLOCKED")

    def test_listener_connection_and_peer(self):
        cases = [
            (lambda o: o["listener"].update(endpoint="/run/vm0a/other/sink"), "startup.listener_mismatch"),
            (lambda o: o["listener"].update(bound_by="guest"), "startup.listener_mismatch"),
            (lambda o: o["listener"].update(epoch=1), "startup.listener_mismatch"),
            (lambda o: o["listener"].update(connections=0), "startup.no_connection"),
            (lambda o: o["listener"].update(connections=2), "startup.extra_connection"),
            (lambda o: o["listener"].update(handshake_version=2), "startup.handshake"),
            (lambda o: o["listener"].update(handshake_version=True), "startup.handshake"),
            (lambda o: o["listener"]["peer"].update(exe_sha256=fixtures.sha("runsc")), "startup.peer_unbound"),
            (lambda o: o["listener"]["peer"].update(uid=65534), "startup.peer_unbound"),
        ]
        for edit, reason in cases:
            with self.subTest(reason=reason):
                self.blocked(edit, reason)

    def test_exact_session_and_sink(self):
        cases = [
            (lambda o: o["trace_list"].update(sessions=[]), "startup.session_missing"),
            (lambda o: o["trace_list"]["sessions"].append(copy.deepcopy(o["trace_list"]["sessions"][0])),
             "startup.session_ambiguous"),
            (lambda o: o["trace_list"]["sessions"][0].update(name="Other"), "startup.session_ambiguous"),
            (lambda o: o["trace_list"]["sessions"][0]["sinks"][0].update(name="null"), "startup.sink_mismatch"),
            (lambda o: o["trace_list"]["sessions"][0]["sinks"].append({"name": "remote", "dropped": 0}),
             "startup.sink_mismatch"),
            (lambda o: o["trace_list"]["sessions"][0]["sinks"][0].update(dropped=1), "startup.counters_nonzero"),
            (lambda o: o["trace_list"].update(parsed=False), "startup.missing_evidence"),
        ]
        for edit, reason in cases:
            with self.subTest(reason=reason):
                self.blocked(edit, reason)

    def test_reviewed_session_configuration(self):
        def ignore_missing(o):
            o["session"]["trace_session"]["ignore_missing"] = True

        def ignore_setup(o):
            o["session"]["trace_session"]["sinks"][0]["ignore_setup_error"] = True

        def extra_point(o):
            o["session"]["trace_session"]["points"].append(
                {"name": "syscall/ftruncate/enter", "context_fields": ["time"]})

        def other_endpoint(o):
            o["session"] = expected_session("/run/vm0a/other/sink")
        for edit in (ignore_missing, ignore_setup, extra_point, other_endpoint):
            self.blocked(edit, "startup.session_config_mismatch")
        with self.assertRaises(ValueError):
            expected_session("/tmp/x\"}")

    def test_environment_flags_version_state_and_counters(self):
        cases = [
            (lambda o: o["invocation"]["env"].append("GVISOR_SIDECAR_BINARIES_DIR"), "startup.env_override"),
            (lambda o: o["invocation"].update(env=[]), "startup.env_override"),
            (lambda o: o["invocation"].update(env=[1]), "startup.env_override"),
            (lambda o: o["invocation"]["flags"].remove("--network=none"), "startup.flag_missing"),
            (lambda o: o["invocation"]["flags"].append("--ignore-cgroups"), "startup.flag_missing"),
            (lambda o: o["invocation"]["flags"].append("--debug"), "startup.flag_missing"),
            (lambda o: o.update(version_text="runsc version release-20261207.5\nspec: 1.1.0\n"),
             "startup.version_mismatch"),
            (lambda o: o.update(version_text="runsc version release-20261207.4\n"), "startup.version_mismatch"),
            (lambda o: o["state"].update(status="running"), "startup.state_mismatch"),
            (lambda o: o["state"].update(id="d" * 64), "startup.state_mismatch"),
            (lambda o: o["create"].update(rc=1), "startup.create_failed"),
            (lambda o: o["create"].update(rc=None), "startup.create_failed"),
            (lambda o: o["counters"].update(frames_total=1), "startup.counters_nonzero"),
            (lambda o: o["counters"].update(invalid=1), "startup.counters_nonzero"),
            (lambda o: o["counters"].update(dropped_hdr=-1), "startup.missing_evidence"),
            (lambda o: o.update(workload_started=True), "startup.workload_already_started"),
            (lambda o: o.update(workload_started=None), "startup.workload_already_started"),
            (lambda o: o.update(source="guest"), "startup.missing_evidence"),
            (lambda o: o.update(runtime_verified=True), "startup.missing_evidence"),
        ]
        for edit, reason in cases:
            with self.subTest(reason=reason):
                self.blocked(edit, reason)


class NegativeControls(unittest.TestCase):
    def test_held_needs_intended_cause_and_no_workload(self):
        self.assertEqual(check_negative_control(held()), {"status": "HELD", "reasons": []})
        unknown = held("unknown_point", create={"rc": 0, "cause": "created"},
                       state_after={"exists": True, "status": "created"},
                       warnings=["unable to configure event session"])
        self.assertEqual(check_negative_control(unknown)["status"], "HELD")

    def test_missing_result_and_wrong_cause(self):
        for edits, status, reason in (
                ({"create": {"cause": "sink_connect_refused"}}, "INCONCLUSIVE", "control.missing_result"),
                ({"create": {"rc": None, "cause": "x"}}, "INCONCLUSIVE", "control.missing_result"),
                ({"create": {"rc": 2, "cause": "wrong_cli_option"}}, "FAILED", "control.wrong_cause"),
                ({"create": {"rc": 0, "cause": "created"}}, "FAILED", "control.wrong_cause"),
                ({"state_after": None}, "INCONCLUSIVE", "control.no_workload_unproven"),
                ({"warnings": "text"}, "INCONCLUSIVE", "control.missing_result")):
            r = check_negative_control(held(**edits))
            self.assertEqual(r["status"], status, edits)
            self.assertIn(reason, r["reasons"])

    def test_a_warning_with_a_running_sandbox_is_not_a_control(self):
        ran = held("unknown_point", create={"rc": 0, "cause": "created"},
                   trace_list={"parsed": True, "sessions": []}, start_issued=True, frames_total=11,
                   state_after={"exists": True, "status": "running"},
                   warnings=["unable to configure event session"])
        r = check_negative_control(ran)
        self.assertEqual(r["status"], "FAILED")
        self.assertIn("control.warning_only", r["reasons"])
        self.assertIn("control.workload_started", r["reasons"])
        present = held("unknown_point", create={"rc": 0, "cause": "created"},
                       trace_list={"parsed": True, "sessions": [{"name": "Default", "sinks": []}]},
                       state_after={"exists": True, "status": "created"})
        self.assertIn("control.wrong_cause", check_negative_control(present)["reasons"])
        for state in ({"exists": True, "status": "stopped"}, {"exists": True, "status": "running"}):
            r = check_negative_control(held(state_after=state))
            self.assertIn("control.workload_started", r["reasons"])
        self.assertIn("control.workload_started",
                      check_negative_control(held(frames_total=1))["reasons"])

    def test_unknown_and_malformed_controls(self):
        for obs in (None, {}, {"control": ["x"]}, held(control="other"), held(control=None)):
            r = check_negative_control(obs)
            self.assertEqual(r["status"], "INCONCLUSIVE")
            self.assertTrue(r["reasons"])


if __name__ == "__main__":
    unittest.main()
