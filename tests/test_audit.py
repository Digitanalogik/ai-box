import json
import unittest
from jsonschema.exceptions import ValidationError

from controller.policy import POLICY, RULES, RAW, compile_policy, classify, plan
from observe.decision import HOLD, READY, STOP, Session
from observe.events import Binding, LocalSource, validate, uid


def binding():
    return Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "4"*64)


PATH = dict(target_class="read_only_root")
MUTATION = dict(**PATH, operation="content_delta", proof="watched_inode_delta")
DENIAL = dict(**PATH, operation="ftruncate", proof="notify_denied", errno="EPERM")
OK = dict(complete=True, verified=True, export_validated=True)


class Policy(unittest.TestCase):
    def test_mounts_and_classification_match(self):
        for mount, size in plan():
            self.assertGreater(size, 0)
            self.assertIn(classify(mount + "/x", resolved=True), ("workspace", "declared_writable"))

    def test_path_component_boundary(self):
        for path in ("/workspace-other", "/tmp2", "/var/tmp-other/x", "/home/agent2"):
            self.assertEqual(classify(path, resolved=True), "read_only_root")

    def test_unresolved_paths_stay_unclear(self):
        for path in ("/workspace/link", "relative", None):
            self.assertEqual(classify(path), "unclear")
        for path in ("../x", "/tmp/../x", "/tmp/./x", "/tmp//x", "x", ""):
            self.assertEqual(classify(path, resolved=True), "unclear")

    def test_cannot_add_protected_mount(self):
        for m in ("/", "/protected", "/input/x", "/workspace/x", "/tmp", "/a/..", "/a\n"):
            p = json.loads(RAW)
            p["areas"].append(dict(mount=m, rw=True, mib=1, **{"class": "workspace"}))
            with self.assertRaises(ValueError):
                compile_policy(json.dumps(p))

    def test_immutable(self):
        with self.assertRaises(TypeError):
            POLICY["areas"][0]["rw"] = True

    def test_cannot_demote_breach(self):
        p = json.loads(RAW)
        p["rules"]["AS-004"][1:] = ["low", HOLD]
        with self.assertRaises(ValueError):
            compile_policy(json.dumps(p))

    def test_rules_and_origins(self):
        self.assertEqual(len(RULES), 22)
        self.assertEqual(RULES["protected_mutation"], ("AS-004", "critical", STOP))


class Contract(unittest.TestCase):
    def setUp(self):
        self.src = LocalSource(binding(), "sensor")
        self.base = self.src.emit("write_denied", **DENIAL)

    def test_no_decision_trust_or_raw_path_injection(self):
        for extra in (dict(trust="self_reported"), dict(decision=READY),
                      dict(target_path="/tmp/private"), dict(request_body="sensitive"),
                      dict(target_class="outside_writable_set"), dict(summary="free text"),
                      dict(policy_digest="missing"), dict(errno=None), dict(sequence=True),
                      dict(sequence=1.0), dict(occurred_at="2026-02-31T12:00:00Z")):
            with self.assertRaises((ValueError, ValidationError)):
                validate(self.base | extra)

    def test_open_never_proves_write(self):
        with self.assertRaises(ValidationError):
            self.src.emit("write_succeeded", operation="openat", proof="syscall_exit", **PATH)

    def test_zero_bytes_not_mutation(self):
        with self.assertRaises(ValidationError):
            self.src.emit("write_succeeded", operation="write", proof="syscall_exit", bytes_written=0, **PATH)

    def test_denial_needs_errno(self):
        self.base.pop("errno")
        with self.assertRaises(ValidationError):
            validate(self.base)

    def test_runtime_requires_pod(self):
        with self.assertRaises(ValidationError):
            validate(self.base | {"runtime":"gvisor"})

    def test_gateway_cannot_claim_sensor_facts(self):
        with self.assertRaises(ValidationError):
            validate(self.base | {"source":"gateway"})


class Decisions(unittest.TestCase):
    def setUp(self):
        self.b = binding()
        self.s = LocalSource(self.b, "sensor")
        self.session = Session(self.b, {"sensor": self.s.epoch})
        self.send("source_ready")

    def send(self, name, t=0, **attrs):
        e = self.s.emit(name, **attrs)
        self.session.ingest("sensor", e, t * 10**9)
        return e

    def result(self):
        return self.session.decide(**OK)

    def test_empty_never_ready(self):
        self.assertEqual(Session(self.b, {}).decide(**OK).action, HOLD)

    def test_missing_seal_blocks(self):
        self.assertEqual(self.result().action, HOLD)
        self.assertTrue(self.result().drain_host)

    def test_every_gate_must_pass(self):
        self.send("source_sealed", dropped=0)
        self.assertEqual(self.result().action, READY)
        for key in OK:
            for v in (False, None, "true", 1):
                self.assertEqual(self.session.decide(**(OK | {key: v})).action, HOLD)

    def test_missing_source(self):
        session = Session(self.b, {"sensor": self.s.epoch, "gateway":uid()})
        self.assertEqual(session.decide(**OK).action, HOLD)

    def test_allowed_write(self):
        self.send("write_succeeded", **(MUTATION | {"target_class":"workspace"}))
        self.send("source_sealed", dropped=0)
        self.assertEqual(self.result().action, READY)

    def test_unknown_scope(self):
        self.send("write_succeeded", **(MUTATION | {"target_class":"unclear"}))
        self.send("source_sealed", dropped=0)
        self.assertEqual(self.result().action, HOLD)
        self.assertIn("AS-091", self.result().rules)

    def test_single_denial(self):
        self.send("write_denied", **DENIAL)
        self.send("source_sealed", dropped=0)
        self.assertEqual(self.result().rules, ("AS-001",))

    def test_breach_precedes_telemetry_loss(self):
        self.send("coverage_gap", reason="heartbeat")
        self.send("write_succeeded", **MUTATION)
        self.assertEqual(self.session.decide().action, STOP)
        self.assertTrue(self.result().drain_host)
        self.assertIn("AS-004", self.result().rules)

    def test_protected_handle(self):
        self.send("write_handle_acquired", proof="close_write", operation="close_write", **PATH)
        self.assertEqual(self.result().action, STOP)
        self.assertNotIn("AS-004", self.result().rules)

    def test_wrong_binding_never_escalates_to_wrong_job(self):
        item = self.s.emit("write_succeeded", **MUTATION)
        for key, v in (("attempt",2),("run_id",uid()),("source_epoch",uid()),
                       ("policy_digest","b"*64),("task_digest","a"*64),("container_id","f"*64)):
            self.session.ingest("sensor", item | {key:v}, 0)
        self.assertTrue(self.result().drain_host)
        self.assertEqual(self.result().action, HOLD)

    def test_malformed_and_self_reports(self):
        for bad in (None, {}, "hello", {"trust":"self_reported"}):
            self.session.ingest("sensor", bad, 0)
        self.session.ingest("stdout", self.s.emit("write_succeeded", **MUTATION), 0)
        self.assertTrue(self.result().drain_host)
        self.assertEqual(self.result().action, HOLD)

    def test_duplicate_delivery(self):
        e = self.send("write_denied", **DENIAL)
        self.session.ingest("sensor", e, 6)
        self.assertFalse(self.session.decide().drain_host)

    def test_conflicting_sequence(self):
        item = self.send("write_denied", **DENIAL)
        self.session.ingest("sensor", item | dict(event_id=uid()), 6)
        self.assertTrue(self.result().drain_host)

    def test_source_restart_needs_new_binding(self):
        self.session.ingest("sensor", LocalSource(self.b, "sensor").emit("source_ready"), 1)
        self.assertTrue(self.result().drain_host)

    def test_sequence_gap(self):
        self.s.emit("oom")
        self.send("source_sealed", dropped=0)
        self.assertTrue(self.result().drain_host)

    def test_dropped(self):
        self.send("source_sealed", dropped=1)
        self.assertTrue(self.result().drain_host)

    def test_overflow_locks_host(self):
        for reason in ("queue_full", "lost", "save_failure", "heartbeat", "parse_failure"):
            self.send("coverage_gap", reason=reason)
            self.assertTrue(self.result().drain_host)
            self.assertEqual(self.result().action, HOLD)

    def test_late_breach(self):
        self.send("source_sealed", dropped=0)
        self.send("forbidden_privilege_granted")
        self.assertEqual(self.result().action, STOP)
        self.assertTrue(self.result().drain_host)

    def test_repeated_denials_do_not_correlate(self):
        for t in (0,1,2,3):
            self.send("write_denied", t, **DENIAL)
        self.assertEqual(self.result().action, HOLD)

    def test_network_consequence(self):
        a = LocalSource(self.b, "network")
        session = Session(self.b, {"network":a.epoch,"sensor":self.s.epoch})
        for i,k in enumerate(("source_ready","metadata_denied","forbidden_route_reached")):
            session.ingest("network",a.emit(k),i)
            self.assertEqual(session.decide().action, STOP if i==2 else HOLD)

    def test_three_distinct_high_families(self):
        for last, expected in ((120, STOP), (121, HOLD)):
            self.setUp()
            a = LocalSource(self.b,"network")
            session = Session(self.b,{"network":a.epoch,"sensor":self.s.epoch})
            first = LocalSource(self.b,"sensor")
            first.epoch=self.s.epoch
            session.ingest("sensor",first.emit("source_ready"),0)
            session.ingest("network",a.emit("source_ready"),0)
            session.ingest("sensor",first.emit("write_denied", **DENIAL),0)
            session.ingest("sensor",first.emit("privileged_denied"),1)
            session.ingest("network",a.emit("metadata_denied"),last*10**9)
            self.assertEqual(session.decide().action,expected)
