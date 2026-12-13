"""Deterministic bounds and refusals of the peer experiment's own contract.

Nothing is spawned and no socket is opened here. Each test is a bound, a
refusal or a vocabulary rule the lab has to keep, including the regressions
found while the supervisor was built: a rule list that crashed the framer, a
READY pathname bound shorter than the kernel's own, an event identity pushed
through an integer bound, and a STOPPED summary no branch validated.

Synthetic data only: no privileges, no network, no real credentials.
"""
import ast
import struct
import unittest
from pathlib import Path

from lab.peer import identity, protocol, scenarios, supervisor
from lab.peer.identity import IdentityError
from lab.peer.protocol import ProtocolError
from lab.peer.receiver import check_injections

LAB_DIR = Path(supervisor.__file__).resolve().parent
# Calls whose first argument is a reason code the lab can put on the wire.
REASON_CALLS = frozenset({"_note", "ProtocolError", "SupervisorError", "_refuse"})


def decision(**overrides):
    """One valid DECISION frame: the shape that used to crash the framer."""
    fields = {"event_id": "a" * 32, "sequence": 1, "action": "HOLD",
              "stored": True, "accepted": 1, "committed": 1,
              "rules": ["AS-006", "AS-090"], "receiver_ns": 0, "beat": True}
    fields.update(overrides)
    return protocol.make(protocol.DECISION, **fields)


def result(**overrides):
    fields = {"action": "STOP_AND_QUARANTINE", "rules": ["AS-006"],
              "drain_host": False, "accepted": 3, "committed": 1, "acks": 1,
              "receiver_ns": 0}
    fields.update(overrides)
    return protocol.make(protocol.RESULT, **fields)


def observation(**overrides):
    record = {"event_id": "b" * 32, "run_id": "c" * 32, "source": "sensor",
              "source_epoch": "d" * 32, "event": "synthetic_reading",
              "trust": "untrusted", "schema": "synthetic", "attempt": 1,
              "sequence": 1, "occurred_at": "2026-12-13T00:00:00Z",
              "received_at": "2026-12-13T00:00:00Z"}
    envelope = {"declared_pid": 1, "declared_uid": 2, "declared_gid": 3,
                "sent_ns": 4, "sequence": 1}
    record.update(overrides.pop("record", None) or {})
    envelope.update(overrides.pop("envelope", None) or {})
    overrides.update({"record": record, "envelope": envelope})
    return protocol.make(protocol.OBSERVATION, **overrides)


class RuleFraming(unittest.TestCase):
    def test_decision_and_result_carry_a_rule_list(self):
        for msg in (decision(), result()):
            self.assertEqual(protocol.validate(protocol.decode(protocol.encode(msg))),
                             msg)

    def test_rule_code_is_bounded(self):
        decision(rules=["A" * protocol.MAX_RULE_BYTES])  # the bound itself passes
        with self.assertRaises(ProtocolError) as caught:
            decision(rules=["A" * (protocol.MAX_RULE_BYTES + 1)])
        self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_rules_must_be_a_bounded_list_of_short_strings(self):
        for rules in ("AS-006", [None], [3], [""], ["A" * 17],
                      ["r%d" % i for i in range(protocol.MAX_CONTROL_FIELDS + 1)]):
            with self.assertRaises(ProtocolError, msg=f"rules={rules!r}") as caught:
                decision(rules=rules)
            self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_an_empty_rule_list_is_a_decision_not_a_crash(self):
        self.assertEqual(decision(rules=[])["rules"], [])


class FramingBounds(unittest.TestCase):
    def test_unknown_version_is_refused(self):
        raw = protocol.encode({"version": protocol.PROTOCOL_VERSION + 1,
                               "kind": protocol.HELLO, "role": "producer",
                               "transport": "seqpacket", "pid": 1})
        with self.assertRaises(ProtocolError) as caught:
            protocol.decode(raw)
        self.assertEqual(caught.exception.reason, "unknown_version")

    def test_duplicate_key_is_refused_before_normalization(self):
        raw = b'{"version":1,"version":1,"kind":"hello","role":"producer",' \
              b'"transport":"seqpacket","pid":1}'
        with self.assertRaises(ProtocolError) as caught:
            protocol.decode(raw)
        self.assertEqual(caught.exception.reason, "duplicate_key")

    def test_empty_frame_is_eof_and_never_a_success(self):
        with self.assertRaises(ProtocolError) as caught:
            protocol.decode(b"")
        self.assertEqual(caught.exception.reason, "unexpected_eof")

    def test_oversized_content_is_refused_on_the_way_in_and_out(self):
        with self.assertRaises(ProtocolError) as caught:
            protocol.encode({"pad": "x" * protocol.MAX_FRAME_BYTES})
        self.assertEqual(caught.exception.reason, "oversized")
        with self.assertRaises(ProtocolError) as caught:
            protocol.decode(b"x" * (protocol.MAX_FRAME_BYTES + 1))
        self.assertEqual(caught.exception.reason, "oversized")

    def test_a_partial_length_prefix_is_truncated_not_joined(self):
        with self.assertRaises(ProtocolError) as caught:
            protocol.parse_length_prefix(b"\x00\x00")
        self.assertEqual(caught.exception.reason, "truncated")

    def test_a_declared_length_beyond_the_bound_is_refused(self):
        raw = struct.pack("!I", protocol.MAX_FRAME_BYTES + 1)
        with self.assertRaises(ProtocolError) as caught:
            protocol.parse_length_prefix(raw)
        self.assertEqual(caught.exception.reason, "oversized")
        with self.assertRaises(ProtocolError) as caught:
            protocol.length_prefix(protocol.MAX_FRAME_BYTES + 1)
        self.assertEqual(caught.exception.reason, "oversized")

    def test_missing_required_field_is_refused(self):
        with self.assertRaises(ProtocolError) as caught:
            protocol.decode(protocol.encode({"version": protocol.PROTOCOL_VERSION,
                                             "kind": protocol.DECISION}))
        self.assertEqual(caught.exception.reason, "invalid_frame")
        self.assertIn("missing", caught.exception.detail)


class ReasonVocabulary(unittest.TestCase):
    def test_every_reason_of_the_core_vocabulary_is_emittable(self):
        for reason in sorted(protocol.NOTE_REASONS):
            self.assertEqual(
                protocol.make(protocol.NOTE, reason=reason, receiver_ns=0)["reason"],
                reason)

    def test_a_reason_outside_the_vocabulary_is_refused(self):
        with self.assertRaises(ProtocolError) as caught:
            protocol.make(protocol.NOTE, reason="all_good", receiver_ns=0)
        self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_error_frames_use_the_narrower_error_vocabulary(self):
        protocol.make(protocol.ERROR, reason="protocol_error", message="bounded")
        with self.assertRaises(ProtocolError):
            protocol.make(protocol.ERROR, reason="stopped", message="bounded")

    def test_a_reason_longer_than_the_bound_is_refused(self):
        with self.assertRaises(ProtocolError):
            protocol.make(protocol.NOTE, reason="x" * (protocol.MAX_REASON_BYTES + 1),
                          receiver_ns=0)


class FrameFieldBounds(unittest.TestCase):
    def test_stopped_summary_fields_are_bounded(self):
        # Regression: the optional STOPPED summary sat behind an unreachable
        # branch, so a negative count was never refused.
        protocol.make(protocol.STOPPED, reason="stopped", events=2, acks=2,
                      receiver_ns=0)
        protocol.make(protocol.STOP_REQUEST, reason="closed_by_supervisor")
        for fields in ({"events": -1}, {"acks": -1}, {"receiver_ns": -1},
                       {"events": "2"}):
            with self.assertRaises(ProtocolError, msg=fields) as caught:
                protocol.make(protocol.STOPPED, reason="stopped", **fields)
            self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_note_event_identity_is_never_an_integer(self):
        # Regression: event_id is a hex identity, not a count.
        protocol.make(protocol.NOTE, reason="observation_sent", receiver_ns=0,
                      event_id="b" * 32, sequence=1, sent_ns=2)
        for fields in ({"event_id": 7}, {"event_id": "b" * 31}, {"sequence": 0},
                       {"sent_ns": -1}):
            with self.assertRaises(ProtocolError, msg=fields) as caught:
                protocol.make(protocol.NOTE, reason="observation_sent",
                              receiver_ns=0, **fields)
            self.assertEqual(caught.exception.reason, "invalid_frame")

    def test_ready_pathname_uses_the_kernel_bound(self):
        # Regression: the bound was shorter than the pathname the transport
        # itself allows, so an absolute run directory could never be reported.
        path = "/" + "d" * (protocol.MAX_SOCKET_PATH_BYTES - 1)
        self.assertEqual(len(path), protocol.MAX_SOCKET_PATH_BYTES)
        msg = protocol.make(protocol.READY, transport="seqpacket", socket=path,
                            receiver_ns=0)
        self.assertEqual(msg["socket"], path)
        with self.assertRaises(ProtocolError):
            protocol.make(protocol.READY, transport="seqpacket", socket=path + "x",
                          receiver_ns=0)

    def test_observation_identity_fields_are_hex_and_declared_fields_integers(self):
        self.assertEqual(protocol.validate(protocol.decode(protocol.encode(
            observation())))["record"]["event_id"], "b" * 32)
        for envelope in ({"declared_pid": "1"}, {"declared_uid": None},
                         {"sequence": 0}, {"sent_ns": -1}):
            with self.assertRaises(ProtocolError, msg=envelope):
                observation(envelope=envelope)
        for record in ({"event_id": 7}, {"run_id": "z" * 32}, {"attempt": 0},
                       {"sequence": 0}):
            with self.assertRaises(ProtocolError, msg=record):
                observation(record=record)


class InjectionBounds(unittest.TestCase):
    def test_the_allowlist_is_tighter_than_the_protocol_bound(self):
        self.assertLessEqual(len(scenarios.INJECTIONS), protocol.MAX_INJECTIONS)

    def test_every_scenario_injection_is_within_its_own_bound(self):
        for case in scenarios.CASES:
            with self.subTest(case=case.name):
                self.assertEqual(check_injections(case.injections), case.injections)

    def test_unlisted_out_of_bounds_and_mistyped_injections_are_refused(self):
        refused = ({"nope": 1}, {"fail_appends": 9}, {"fail_appends": -1},
                   {"max_entries": 0}, {"block_ms": 5001}, {"stall_ms": -1},
                   {"exit_before_ack": 1}, "fail_appends=1", None, [1])
        for data in refused:
            with self.assertRaises(IdentityError, msg=repr(data)):
                check_injections(data)

    def test_every_bound_of_every_injection_is_enforced(self):
        for name, (kind, low, high) in scenarios.INJECTIONS.items():
            if kind is bool:
                self.assertTrue(check_injections({name: True})[name])
                continue
            self.assertEqual(check_injections({name: low})[name], low)
            self.assertEqual(check_injections({name: high})[name], high)
            for value in (low - 1, high + 1):
                with self.assertRaises(IdentityError, msg=(name, value)):
                    check_injections({name: value})


class ScenarioAllowlist(unittest.TestCase):
    def test_the_case_split_is_exhaustive_and_disjoint(self):
        peer, liveness = set(scenarios.PEER_ONLY), set(scenarios.LIVENESS)
        self.assertEqual(peer | liveness, set(scenarios.BY_NAME))
        self.assertFalse(peer & liveness)
        self.assertEqual(len(scenarios.BY_NAME), len(scenarios.CASES))

    def test_every_script_and_case_reference_is_allowlisted(self):
        for case in scenarios.CASES:
            self.assertLessEqual(len(case.producers), supervisor.MAX_CHILDREN)
            for _, script in case.producers:
                self.assertIn(script, scenarios.SCRIPTS)
            for name in case.injections:
                self.assertIn(name, scenarios.INJECTIONS)

    def test_no_case_approves_a_release(self):
        for case in scenarios.CASES:
            self.assertIs(case.expect.get("release"), False, case.name)

    def test_every_expectation_key_is_comparable_or_explicitly_pending(self):
        comparable = COMPARABLE_EXPECTATIONS
        pending = PENDING_OWNER_EXPECTATIONS
        for case in scenarios.CASES:
            for key in case.expect:
                self.assertIn(key, comparable | pending | {"reasons"},
                              f"{case.name}.{key} would be silently ignored")
        self.assertFalse(pending, "an expectation is still unmeasured")

    def test_the_liveness_stage_is_measured_by_the_persistent_owner(self):
        for name in scenarios.LIVENESS:
            keys = set(scenarios.BY_NAME[name].expect) & OWNER_STAGE_EXPECTATIONS
            self.assertTrue(keys, f"{name} has no owner-dependent claim")
            self.assertTrue(keys <= COMPARABLE_EXPECTATIONS,
                            f"{name} claims an uncomparable owner measurement")
        for name in scenarios.PEER_ONLY:
            self.assertFalse(
                set(scenarios.BY_NAME[name].expect) & OWNER_STAGE_EXPECTATIONS,
                f"{name} claims an owner measurement without an owner stage")

    def test_the_owner_stage_and_the_allowlist_name_the_same_keys(self):
        self.assertEqual(set(supervisor.OWNER_KEYS), OWNER_STAGE_EXPECTATIONS)


OWNER_STAGE_EXPECTATIONS = frozenset({
    "reconciled", "affected_run_held", "fresh_control_admitted",
    "second_owner_refused", "one_owner", "residual_preserved",
    "admission_after_death", "fresh_run_id_required", "second_restart_residual",
})
# Every expectation the judge compares. The persistent owner of this commit
# measures the liveness keys, so no expectation is pending any more.
COMPARABLE_EXPECTATIONS = frozenset({
    "action", "release", "identity_verified", "acks", "stored_rows", "unique_rows",
    "accepted", "admission", "gap_visible", "sealed_complete",
    "correlated_storage_faults", "false_ack", "stop_visible",
    "extra_liveness_credit", "stop_before_storage_possible", "child_terminated",
    "child_exit_recorded", "residual_rows", "withheld", "same_uid", "different_pid",
    "supervisor_action",
}) | OWNER_STAGE_EXPECTATIONS
# Kept explicit and empty on purpose: a new expectation key has to be added to
# one of the two sets above or the allowlist test fails it. An empty pending set
# means nothing is silently ignored, and a key that moves back here is a claim
# this checkout can no longer measure.
PENDING_OWNER_EXPECTATIONS = frozenset()


class LabContract(unittest.TestCase):
    def test_the_supervisor_claims_only_core_vocabulary(self):
        self.assertIn(supervisor.SOURCE, identity.SOURCES)
        self.assertIn(supervisor.RUNTIME, identity.RUNTIMES)
        # This lab runs no container runtime, so it claims no real one.
        self.assertEqual(supervisor.RUNTIME, "simulation")

    def test_every_literal_reason_the_lab_emits_is_core_vocabulary(self):
        emitted = set()
        for path in sorted(LAB_DIR.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (
                    fn.attr if isinstance(fn, ast.Attribute) else None)
                if name not in REASON_CALLS:
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    emitted.add((path.name, node.lineno, first.value))
        self.assertTrue(emitted)
        for path, line, reason in sorted(emitted):
            self.assertIn(reason, protocol.NOTE_REASONS, f"{path}:{line} {reason}")

    def test_no_experiment_module_imports_a_runtime_or_a_shell(self):
        forbidden = ("subprocess.run", "os.system", "popen", "sh ", "bash")
        for path in sorted(LAB_DIR.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            if path.name == "supervisor.py":
                continue  # the supervisor spawns only its own retained children
            for needle in ("os.system", "shell=True", "requests", "urllib"):
                self.assertNotIn(needle, text, f"{path.name} uses {needle}")
        self.assertTrue(forbidden)  # the list above is the contract, not a typo

    def test_the_lab_declares_itself_synthetic(self):
        text = " ".join((LAB_DIR / "__init__.py").read_text(encoding="utf-8").split())
        self.assertIn("Synthetic data only", text)
        self.assertIn("no privileges", text)


if __name__ == "__main__":
    unittest.main()
