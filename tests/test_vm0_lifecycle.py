"""VM-0a lifecycle validator. Synthetic observations and in-memory doubles only."""
import copy
import unittest

from lab.vm0 import doubles, fixtures, lifecycle
from lab.vm0.fixtures import NONCE, OTHER_ID, VM_ID

DESTRUCTIVE = {"DELETE", "DESTROY", "UNDEFINE", "PURGE", "STOP", "KILL", "REMOVE", "CLEANUP",
               "SHUTDOWN", "WIPE", "RESET"}
INVARIANTS = {"runtime_verified": False, "release_enabled": False, "advance": False,
              "completeness": "UNPROVEN", "recommend_vm1": False}


def run(observations, **kw):
    a, raw = fixtures.attempt(observations=observations, preserve=False)
    return lifecycle.validate(a, raw, **kw)


def happy():
    return fixtures.stages()[0]


class Invariants(unittest.TestCase):
    def check(self, result):
        for key, value in INVARIANTS.items():
            self.assertEqual(result[key], value, key)
        self.assertEqual(result["terminal"], "PRESERVE_FOR_REVIEW")
        self.assertEqual(result["destructive_actions"], 0)
        for action in result["next_actions"]:
            self.assertIn(action["verb"], lifecycle.VERBS)
            if "name" in action:
                self.assertIn(action["verb"], lifecycle.BY_NAME)
                self.assertNotEqual(result["status"], "BLOCKED")

    def assert_blocked(self, result, stage, reason):
        self.check(result)
        self.assertEqual(result["status"], "BLOCKED", result["reasons"])
        self.assertEqual(result["blocked_at"], stage)
        self.assertIn(reason, result["reasons"])


class HappyPath(Invariants):
    def test_complete_attempt_still_ends_in_preservation_for_review(self):
        a, raw = fixtures.attempt()
        r = lifecycle.validate(a, raw)
        self.check(r)
        self.assertEqual(r["status"], "COMPLETE_PENDING_REVIEW")
        self.assertEqual((r["setup"], r["collection"], r["pair"]), ("OK", "OK", "MATCHED"))
        self.assertTrue(r["preserved"])
        self.assertEqual(r["next_actions"], [])
        self.assertEqual(r["label"], "SIMULATED")
        self.assertEqual(r["cases"]["erofs"]["observation"], "EROFS_OBSERVED")
        self.assertEqual(r["cases"]["idle"]["observation"], "IDLE_PATTERN_ONLY")
        self.assertEqual(r["cases"]["idle"]["attempt_absent"], "NOT_INFERRED")
        self.assertEqual(r["decision_hint"], "SIMULATION_ONLY")

    def test_without_preservation_the_only_next_action_is_preserve(self):
        r = run(happy())
        self.check(r)
        self.assertEqual(r["status"], "INCOMPLETE")
        self.assertEqual(r["next_actions"], [{"verb": "PRESERVE", "id": VM_ID}])

    def test_each_prefix_plans_one_allowed_action(self):
        obs = happy()
        expected = ["LOOKUP_ABSENT", "CREATE", "INVENTORY", "CHECK_MANAGEMENT",
                    "CUT_AND_VERIFY_ISOLATION", "PREFLIGHT", "RUN_CASE", "RUN_CASE", "COLLECT",
                    "PRESERVE"]
        for n, verb in enumerate(expected):
            r = run(obs[:n])
            self.check(r)
            self.assertEqual(len(r["next_actions"]), 1)
            action = r["next_actions"][0]
            self.assertEqual(action["verb"], verb)
            if n < 2:
                self.assertEqual(action["name"], "vm0a-a0001")
                self.assertNotIn("id", action)
            else:
                self.assertEqual(action["id"], VM_ID)
                self.assertNotIn("name", action)
        self.assertEqual(run(obs[:1])["next_actions"],
                         [{"verb": "CREATE", "name": "vm0a-a0001", "owner_nonce": NONCE}])

    def test_driver_issues_only_model_actions(self):
        r, host, _ = doubles.drive()
        self.check(r)
        self.assertEqual(r["status"], "COMPLETE_PENDING_REVIEW")
        self.assertEqual([c["verb"] for c in host.calls][-1], "PRESERVE")
        self.assertFalse({c["verb"] for c in host.calls} & DESTRUCTIVE)

    def test_vocabulary_has_no_destructive_or_cleanup_verb(self):
        self.assertFalse(set(lifecycle.VERBS) & DESTRUCTIVE)
        self.assertFalse(any(word in name.lower() for name in dir(lifecycle)
                             for word in ("delete", "destroy", "cleanup", "purge", "remove")))


class HostFailures(Invariants):
    """Failed launch, unknown lookup, pre-existing VM or changed owner: no destruction."""

    def drive(self, stage, reason, scenario=None, **kw):
        r, host, _ = doubles.drive(scenario, **kw)
        self.assert_blocked(r, stage, reason)
        self.assertTrue(r["preserved"])
        self.assertEqual(host.calls[-1]["verb"], "PRESERVE")
        self.assertNotIn("name", host.calls[-1])
        self.assertFalse(any(c["verb"] in ("RUN_CASE", "PREFLIGHT") for c in host.calls))
        self.assertFalse({c["verb"] for c in host.calls} & DESTRUCTIVE)
        self.assertIn(r["setup"], ("BLOCKED",))
        return r, host

    def test_preexisting_vm_is_left_alone(self):
        other = {"vm0a-a0001": {"id": OTHER_ID, "owner": "0" * 64}}
        r, host = self.drive("absent", "lifecycle.preexisting", existing=other)
        self.assertEqual(host.vms, other)
        self.assertEqual([c["verb"] for c in host.calls], ["LOOKUP_ABSENT", "PRESERVE"])

    def test_unknown_lookup_blocks_before_creation(self):
        for result, code in (("error", "connection_failed"), ("timeout", "none"),
                             ("not_found", "permission_denied"), ("maybe", "no_such_resource")):
            def edit(obs, result=result, code=code):
                obs["lookup"].update(result=result, code=code)
            self.drive("absent", "lifecycle.lookup_unknown", {"absent": edit})

    def test_incomplete_or_contradictory_listing(self):
        self.drive("absent", "lifecycle.lookup_unknown",
                   {"absent": lambda o: o["listing"].update(complete=False)})
        self.drive("absent", "lifecycle.contradictory",
                   {"absent": lambda o: o["listing"]["names"].append("vm0a-a0001")})

    def test_launch_collision_failure_and_interruption(self):
        self.drive("created", "lifecycle.launch_collision", create="collision")
        self.drive("created", "lifecycle.launch_failed", create="failed")
        r, host = self.drive("created", "lifecycle.creation_interrupted", create="interrupted")
        self.assertEqual(host.vms, {})
        self.drive("created", "lifecycle.creation_interrupted",
                   {"created": lambda o: o["lookup"].update(result="unknown")})

    def test_identity_and_ownership(self):
        cases = [
            ("created", "lifecycle.owner_mismatch", lambda o: o["lookup"].update(owner_nonce="2" * 64)),
            ("inventory", "lifecycle.owner_changed", lambda o: o.update(owner_nonce="3" * 64)),
            ("inventory", "lifecycle.id_changed", lambda o: o.update(id=OTHER_ID)),
            ("inventory", "lifecycle.disk_not_owned", lambda o: o["disks"][0].update(owner_nonce="4" * 64)),
            ("inventory", "lifecycle.disk_not_owned", lambda o: o["disks"].append(
                {"key": "pool/unknown.qcow2", "role": "data", "owner_nonce": NONCE, "backing": "none"})),
            ("inventory", "lifecycle.base_writable", lambda o: o["base"].update(read_only=False)),
            ("inventory", "lifecycle.base_writable", lambda o: o["base"].update(owned=True)),
            ("inventory", "lifecycle.duplicate_id", lambda o: o["nics"].update(mgmt=o["nics"]["inet"])),
            ("management", "lifecycle.management_unhealthy",
             lambda o: o["channel"].update(transport_rc=255)),
            ("management", "lifecycle.host_key_mismatch",
             lambda o: o["channel"].update(host_key_fp="SHA256:" + "B" * 43)),
            ("management", "lifecycle.identity_mismatch", lambda o: o["identity"].update(vm_id=OTHER_ID)),
        ]
        for stage, reason, edit in cases:
            with self.subTest(reason=reason):
                r, host = self.drive(stage, reason, {stage: edit})
                if stage != "created":
                    self.assertEqual(host.calls[-1], {"verb": "PRESERVE", "id": VM_ID})

    def test_reused_immutable_id(self):
        self.drive("created", "lifecycle.id_reused", used_ids=frozenset({VM_ID}))
        older = {"vm0a-older": {"id": OTHER_ID, "owner": "0" * 64}}
        r, host = self.drive("created", "lifecycle.id_reused",
                             {"created": lambda o: o["lookup"].update(id=OTHER_ID)}, existing=older)
        self.assertEqual(host.vms["vm0a-older"], older["vm0a-older"])


class EvidenceFailures(Invariants):
    def test_failed_case_allows_one_read_only_collection(self):
        def changed(o):
            o["hashes"]["after"] = fixtures.sha("changed")
        r, host, _ = doubles.drive({("case", "idle"): changed})
        self.assert_blocked(r, "case", "lifecycle.case_failed")
        self.assertIn("pair.hash_changed", r["reasons"])
        self.assertEqual([c["verb"] for c in host.calls][-3:], ["RUN_CASE", "COLLECT", "PRESERVE"])
        self.assertEqual(r["collection"], "BLOCKED")
        self.assertTrue(r["preserved"])

    def test_collection_mismatch_transport_and_extraction(self):
        for reason, edit in (
                ("lifecycle.collection_mismatch", lambda o: o["host_copy"].update(sha256=fixtures.sha("x"))),
                ("lifecycle.collection_mismatch", lambda o: o["host_copy"].update(bytes=1)),
                ("lifecycle.collection_transport_error", lambda o: o.update(transport_rc=255)),
                ("lifecycle.collection_extracted", lambda o: o.update(extracted=True))):
            with self.subTest(reason=reason):
                r, host, _ = doubles.drive({"collection": edit})
                self.assert_blocked(r, "collection", reason)
                self.assertEqual(host.calls[-1], {"verb": "PRESERVE", "id": VM_ID})
                self.assertEqual(sum(c["verb"] == "COLLECT" for c in host.calls), 1)
                self.assertEqual(r["setup"], "OK")
                self.assertEqual(r["collection"], "BLOCKED")

    def test_failed_isolation_or_preflight_runs_no_case(self):
        def leak(o):
            o["after"]["probes"][0]["result"] = "connected"
        def mismatch(o):
            o["manifest"]["members"][1]["sha256"] = fixtures.sha("other")
            o["invocations"], o["version_text"], o["metadata_text"] = [], None, None
        for stage, edit, reason in (("isolation", leak, "isolation.still_connected"),
                                    ("preflight", mismatch, "distribution.hash_mismatch")):
            r, host, _ = doubles.drive({stage: edit})
            self.assert_blocked(r, stage, reason)
            self.assertFalse(any(c["verb"] in ("RUN_CASE", "COLLECT") for c in host.calls))

    def test_preflight_invocation_after_mismatch_is_flagged(self):
        obs = happy()
        obs[5]["manifest"]["members"][0]["mode"] = "0777"
        r = run(obs[:6])
        self.assert_blocked(r, "preflight", "distribution.invoked_after_mismatch")
        self.assertIn("distribution.unsafe_mode", r["reasons"])
        self.assertEqual(r["preflight"]["distribution"], "MISMATCH")
        self.assertEqual(r["preflight"]["metadata"], "NOT_RUN")


class Ordering(Invariants):
    def test_out_of_order_duplicate_and_unknown_stages(self):
        obs = happy()
        swapped = obs[:3] + [obs[4], obs[3]] + obs[5:]
        self.assert_blocked(run(swapped), "isolation", "lifecycle.out_of_order")
        twice = obs[:2] + [dict(obs[1], seq=3)]
        self.assert_blocked(run(twice), "created", "lifecycle.out_of_order")
        unknown = obs[:2] + [dict(obs[2], stage="snapshot")]
        self.assert_blocked(run(unknown), "observation", "lifecycle.unknown_stage")
        self.assert_blocked(run([obs[1]]), "created", "lifecycle.out_of_order")

    def test_sequence_numbers_must_increase(self):
        obs = happy()
        obs[3]["seq"] = 3
        self.assert_blocked(run(obs[:4]), "observation", "lifecycle.duplicate_seq")
        obs = happy()
        obs[2]["seq"] = True
        self.assert_blocked(run(obs[:3]), "observation", "lifecycle.missing_evidence")

    def test_work_after_a_block_is_an_unsafe_transition(self):
        obs = happy()
        for p in obs[4]["after"]["probes"]:
            p["transport_rc"] = 255                    # the old kit continued here
        r = run(obs)
        self.assert_blocked(r, "isolation", "lifecycle.unsafe_transition")
        self.assertEqual(r["observations"], len(obs))
        self.assertEqual([x["seq"] for x in r["preserve"]], [o["seq"] for o in obs])

    def test_runtime_id_from_an_earlier_attempt(self):
        r = run(happy(), used_ids=frozenset({fixtures.CASES["idle"]["cid"]}))
        self.assert_blocked(r, "case", "lifecycle.id_reused")

    def test_two_cases_must_be_distinct(self):
        obs = happy()
        obs[7] = dict(copy.deepcopy(obs[6]), seq=8)
        self.assert_blocked(run(obs[:8]), "case", "lifecycle.case_missing")
        obs = happy()
        obs[6]["case_attempt_id"] = "a0001"
        self.assert_blocked(run(obs[:7]), "case", "lifecycle.duplicate_id")


class Header(Invariants):
    def test_header_controls(self):
        for header, reason in (({"dataset": "mock"}, "lifecycle.dataset_unsupported"),
                               ({"dataset": "real"}, "lifecycle.dataset_unsupported"),
                               ({"platform": "linux-aarch64"}, "lifecycle.platform_unsupported"),
                               ({"runtime_verified": True}, "lifecycle.unexpected_field"),
                               ({"planned_name": "vm0a-other"}, "lifecycle.bad_header"),
                               ({"owner_nonce": "short"}, "lifecycle.bad_header")):
            with self.subTest(header=header):
                a, raw = fixtures.attempt(**header)
                r = lifecycle.validate(a, raw)
                self.assert_blocked(r, "header", reason)
                self.assertEqual(r["next_actions"], [{"verb": "PRESERVE"}])
                self.assertEqual(r["setup"], "BLOCKED")

    def test_name_reuse_and_bounds(self):
        a, raw = fixtures.attempt()
        r = lifecycle.validate(a, raw, used_names=frozenset({"vm0a-a0001"}))
        self.assert_blocked(r, "header", "lifecycle.name_reused")
        self.assertEqual(r["observations"], len(a["observations"]))
        a["observations"] = a["observations"] * 2
        self.assert_blocked(lifecycle.validate(a, raw), "header", "lifecycle.too_many_observations")

    def test_empty_evidence_records_setup_and_collection_separately(self):
        r = run([])
        self.check(r)
        self.assertEqual((r["status"], r["setup"], r["collection"]), ("INCOMPLETE", "MISSING", "NOT_STARTED"))
        self.assertEqual(r["decision_hint"], "FIX_SETUP")
        self.assertEqual(r["next_actions"], [{"verb": "LOOKUP_ABSENT", "name": "vm0a-a0001"}])


class Schema(Invariants):
    def test_missing_extra_and_untrusted_fields(self):
        for index, o in enumerate(happy()):
            for key in [k for k in o if k not in ("seq", "stage")]:
                obs = happy()
                del obs[index][key]
                with self.subTest(stage=o["stage"], key=key):
                    r = run(obs[:index + 1])
                    self.assertEqual(r["status"], "BLOCKED")
                    self.assertTrue({"lifecycle.missing_evidence"} & set(r["reasons"]), r["reasons"])
            obs = happy()
            obs[index]["approved"] = True
            self.assert_blocked(run(obs[:index + 1]), o["stage"], "lifecycle.unexpected_field")
            obs = happy()
            obs[index]["source"] = "guest"
            self.assert_blocked(run(obs[:index + 1]), o["stage"], "lifecycle.untrusted_source")


class Preservation(Invariants):
    def test_preservation_must_cover_everything_and_delete_nothing(self):
        obs = happy()
        p = fixtures.preservation(obs)
        p["refs"] = p["refs"][:-1]
        r = run(obs + [p])
        self.assertIn("lifecycle.preservation_incomplete", r["reasons"])
        self.assertEqual(r["blocked_at"], "preservation")
        self.assertFalse(r["preserved"])
        self.assertEqual(r["next_actions"], [{"verb": "PRESERVE", "id": VM_ID}])
        for edit in ({"deleted": ["overlay"]}, {"vm_kept": False}, {"disks_kept": False}):
            p = dict(fixtures.preservation(obs), **edit)
            r = run(obs + [p])
            self.assertIn("lifecycle.deletion_recorded", r["reasons"])
            self.assertEqual(r["status"], "BLOCKED")

    def test_preservation_digest_binds_each_observation(self):
        obs = happy()
        p = fixtures.preservation(obs)
        obs[2]["base"]["key"] = "base/other.qcow2"         # changed after the record was made
        r = run(obs + [p])
        self.assertIn("lifecycle.preservation_incomplete", r["reasons"])

    def test_nothing_may_follow_preservation(self):
        obs = happy()[:3]
        late = happy()[3]
        r = run(obs + [fixtures.preservation(obs), dict(late, seq=5)])
        self.assertIn("lifecycle.unsafe_transition", r["reasons"])
        self.assertEqual(r["next_actions"], [])

    def test_blocked_attempt_with_valid_preservation_is_closed(self):
        obs = happy()[:2]
        obs[1]["create"] = {"status": "collision", "rc": 1}
        r = run(obs + [fixtures.preservation(obs)])
        self.assert_blocked(r, "created", "lifecycle.launch_collision")
        self.assertTrue(r["preserved"])
        self.assertEqual(r["next_actions"], [])


class Robustness(Invariants):
    """Malformed values never raise and never open an action."""

    VALUES = (None, True, -1, 2 ** 70, "", "x" * 300, [], [[]], {}, {"a": [1]}, 1.5, "../x")

    def test_value_mutations_fail_closed(self):
        base = happy()
        count = 0
        for i, o in enumerate(base):
            for key in o:
                if key in ("seq",):
                    continue
                for value in self.VALUES:
                    obs = happy()
                    obs[i][key] = value
                    a, raw = fixtures.attempt(observations=obs, preserve=False)
                    r = lifecycle.validate(a, raw)
                    self.check(r)
                    self.assertEqual(r["status"], "BLOCKED", (o["stage"], key, value))
                    count += 1
        self.assertGreater(count, 500)

    def test_nested_mutations_fail_closed(self):
        targets = [(1, "lookup", "id"), (2, "disks", 0), (4, "after", "probes"),
                   (5, "approval", "members"), (6, "startup", "listener"), (6, "cut", "actions"),
                   (7, "window", "sha256"), (8, "guest_manifest", "sha256")]
        for i, k1, k2 in targets:
            for value in self.VALUES:
                obs = happy()
                obs[i][k1][k2] = value
                r = run(obs)
                self.check(r)
                self.assertEqual(r["status"], "BLOCKED", (i, k1, k2, value))

    def test_deep_mutations_never_raise(self):
        """Every nested value replaced by odd types: no exception, no opened action."""
        def paths(node, prefix=(), depth=0):
            if depth > 6:
                return
            items = node.items() if isinstance(node, dict) else enumerate(node) \
                if isinstance(node, list) else ()
            for key, value in items:
                yield prefix + (key,)
                yield from paths(value, prefix + (key,), depth + 1)
        base = happy()
        checked = 0
        for path in paths(base):
            if path[1:] == ("seq",):
                continue
            for value in (None, [[]], "x", True, -1):
                obs = happy()
                node = obs
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                r = run(obs)
                self.check(r)
                if r["status"] != "BLOCKED":
                    self.assertEqual(r["next_actions"], [{"verb": "PRESERVE", "id": VM_ID}])
                checked += 1
        self.assertGreater(checked, 1500)

    def test_non_dict_observations_and_deep_nesting(self):
        deep = {}
        cur = deep
        for _ in range(5000):
            cur["x"] = {}
            cur = cur["x"]
        for bad in (None, 3, "absent", [1], deep):
            a, raw = fixtures.attempt(observations=[], preserve=False)
            a["observations"] = [bad]
            r = lifecycle.validate(a, raw)
            self.check(r)
            self.assertEqual(r["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
