"""VM-0a v2 final verifier: an attempt bound to an independent plan and receipt.

The plan and receipt below are built from fixture constants and independently
captured frames, never from the attempt observations that are being judged.
"""
import ast
import copy
import json
from pathlib import Path
import unittest

from lab.vm0 import bound, fixtures as fx, summary
from lab.vm0.reasons import REASONS
from lab.vm0.strict import digest

ROOT = Path(__file__).resolve().parents[1]
INVARIANTS = {"runtime_verified": False, "release_enabled": False, "advance": False,
              "recommend_vm1": False, "completeness": "UNPROVEN", "label": "SIMULATED"}
MARKERS = ("SYNTH-V2-PATH-4c1a", "SYNTH-V2-ENV-8d2e", "SYNTH-V2-GUEST-31f0")


def references(erofs_runtime=None, frames=None, attempt_id=fx.ATTEMPT):
    """Reservation, allocation and later receipts as a controller and observer would hold them."""
    plan = {"schema": "vm0a-plan/1", "attempt_id": attempt_id, "owner_nonce": fx.NONCE,
            "planned_name": "vm0a-" + attempt_id, "vm_id": fx.VM_ID, "host_key_fp": fx.HOST_KEY,
            "approval_sha256": digest(fx.approval()), "target_sha256": fx.sha("canary"), "cases": {}}
    receipt = {"schema": "vm0a-receipt/1", "windows": {},
               "collection": {"files": 6, "bytes": 4096, "sha256": fx.sha("bundle")}}
    for name in ("idle", "erofs"):
        rid = erofs_runtime if name == "erofs" and erofs_runtime else fx.CASES[name]["cid"]
        key = f"{fx.ATTEMPT}-{name}"
        plan["cases"][name] = {"case_attempt_id": key, "runtime_id": rid,
                               "source_epoch": fx.CASES[name]["epoch"],
                               "endpoint": fx.endpoint(name), "window_ref": "w-" + key}
        captured = (frames or {}).get(name) or fx.canary_frames(name, cid=rid)
        receipt["windows"][name] = fx.window(captured, "w-" + key)
    receipt["plan_sha256"] = digest(plan)
    return plan, receipt


def matched():
    a, raw = fx.attempt()
    plan, receipt = references()
    return a, raw, plan, receipt


def assess(*args):
    before = copy.deepcopy(args)
    r = bound.assess(*args)
    assert before == args, "assess changed its input"
    return r


class Common(unittest.TestCase):
    def check(self, r):
        for result in (r, summary.summarize(r)):
            for key, value in INVARIANTS.items():
                self.assertEqual(result[key], value, key)
            self.assertTrue(all(code in REASONS for code in result["reasons"]))
            self.assertEqual(result["destructive_actions"], 0)

    def blocked(self, r, reason=None):
        self.check(r)
        s = summary.summarize(r)
        self.assertEqual((r["status"], s["status"]), ("BLOCKED", "BLOCKED"))
        self.assertNotEqual(r["pair"], "MATCHED")
        self.assertFalse(r["preserved"])                       # no false acknowledgement
        self.assertEqual(r["next_actions"], [{"verb": "PRESERVE"}])   # local only, no guest target
        self.assertIn(s["decision_hint"], ("FIX_SETUP", "FIX_COLLECTION"))
        self.assertTrue(s["reasons"])
        if reason:
            self.assertIn(reason, r["reasons"])
        return r


class Matching(Common):
    def test_matched_pair_binds(self):
        r = assess(*matched())
        self.check(r)
        self.assertEqual((r["status"], r["pair"], r["preserved"], r["next_actions"]),
                         ("COMPLETE_PENDING_REVIEW", "MATCHED", True, []))
        self.assertEqual(r["binding"], {"plan": "BOUND", "setup": "OK", "evidence": "OK"})
        self.assertEqual(summary.summarize(r)["decision_hint"], "SIMULATION_ONLY")

    def test_a_different_but_reserved_runtime_also_binds(self):
        obs, raw = fx.stages()
        rid = "b" * 64
        frames = fx.canary_frames("erofs", cid=rid)
        c = obs[7]
        raw[c["case_attempt_id"]] = frames
        c["window"] = fx.window(frames, c["window"]["ref"])
        c["runtime_id"] = c["startup"]["state"]["id"] = rid
        for action in c["cut"]["actions"]:
            if "id" in action:
                action["id"] = rid
        a, _ = fx.attempt(obs)
        plan, receipt = references(erofs_runtime=rid)
        r = assess(a, raw, plan, receipt)
        self.assertEqual((r["status"], r["pair"]), ("COMPLETE_PENDING_REVIEW", "MATCHED"))
        self.blocked(assess(*matched()[:2], plan, receipt), "lifecycle.contradictory")

    def test_a_valid_local_pair_alone_grants_nothing(self):
        a, raw, plan, receipt = matched()
        for p, rc in ((None, receipt), (plan, None), (None, None)):
            self.blocked(assess(a, raw, p, rc), "lifecycle.missing_evidence")


class PlanBinding(Common):
    def test_each_reserved_fact_is_bound(self):
        cases = [
            ("vm_id", fx.OTHER_ID, "lifecycle.id_changed", "FIX_SETUP"),
            ("host_key_fp", "SHA256:" + "Z" * 43, "lifecycle.host_key_mismatch", "FIX_SETUP"),
            ("owner_nonce", "2" * 64, "lifecycle.owner_mismatch", "FIX_SETUP"),
            ("approval_sha256", fx.sha("another approval"), "lifecycle.preflight_failed", "FIX_SETUP"),
            ("target_sha256", fx.sha("another target"), "pair.different_target", "FIX_COLLECTION"),
        ]
        for key, value, reason, hint in cases:
            with self.subTest(key=key):
                a, raw, plan, receipt = matched()
                plan[key] = value
                receipt["plan_sha256"] = digest(plan)           # an internally consistent reference
                r = self.blocked(assess(a, raw, plan, receipt), reason)
                self.assertEqual(summary.summarize(r)["decision_hint"], hint)

    def test_attempt_identity(self):
        a, raw, plan, receipt = matched()
        plan.update(attempt_id="a0002", planned_name="vm0a-a0002")
        receipt["plan_sha256"] = digest(plan)
        r = self.blocked(assess(a, raw, plan, receipt), "lifecycle.contradictory")
        self.assertEqual(r["blocked_at"], "header")
        self.assertIn("lifecycle.unsafe_transition", r["reasons"])   # collection was never authorized

    def test_each_case_reservation_is_bound(self):
        values = {"case_attempt_id": "a0001-other", "runtime_id": "d" * 64, "source_epoch": 7,
                  "endpoint": "/run/vm0a/elsewhere/sink", "window_ref": "w-elsewhere"}
        for name in ("idle", "erofs"):
            for key, value in values.items():
                with self.subTest(case=name, key=key):
                    a, raw, plan, receipt = matched()
                    plan["cases"][name][key] = value
                    receipt["plan_sha256"] = digest(plan)
                    r = self.blocked(assess(a, raw, plan, receipt))
                    self.assertTrue({"lifecycle.contradictory", "pair.raw_window_mismatch"}
                                    & set(r["reasons"]), r["reasons"])

    def test_plan_shape_and_distinct_identities(self):
        bad = []
        for key in bound.PLAN:
            a, raw, plan, receipt = matched()
            del plan[key]
            bad.append(plan)
        for edit in (lambda p: p.update(extra=1), lambda p: p.update(schema="vm0a-plan/2"),
                     lambda p: p.update(planned_name="vm0a-other"),
                     lambda p: p["cases"].update(third=dict(p["cases"]["idle"])),
                     lambda p: p["cases"].pop("idle"),
                     lambda p: p["cases"]["idle"].update(extra=1)):
            a, raw, plan, receipt = matched()
            edit(plan)
            bad.append(plan)
        for key in bound.PLAN_CASE:                              # both cases share one identity
            a, raw, plan, receipt = matched()
            plan["cases"]["erofs"][key] = plan["cases"]["idle"][key]
            bad.append(plan)
        a, raw, plan, receipt = matched()
        plan["cases"]["idle"]["window_ref"] = plan["attempt_id"]
        bad.append(plan)
        for plan in bad + [None, [], "plan", 7]:
            a, raw, _, receipt = matched()
            if type(plan) is dict:
                receipt["plan_sha256"] = digest(plan)
            self.blocked(assess(a, raw, plan, receipt), "lifecycle.missing_evidence")

    def test_integers_are_strict(self):
        for edit in (lambda p: p["cases"]["idle"].update(source_epoch=True),
                     lambda p: p["cases"]["erofs"].update(source_epoch=2.0),
                     lambda p: p["cases"]["erofs"].update(source_epoch="2")):
            a, raw, plan, receipt = matched()
            edit(plan)
            receipt["plan_sha256"] = digest(plan)
            self.blocked(assess(a, raw, plan, receipt), "lifecycle.missing_evidence")
        self.assertFalse(bound.same(True, 1) or bound.same(1, 1.0) or bound.same([1], (1,)))
        self.assertTrue(bound.same({"a": [1, {"b": "c"}]}, {"a": [1, {"b": "c"}]}))


class ReceiptBinding(Common):
    def test_window_receipts_bind_the_private_frames(self):
        for name in ("idle", "erofs"):
            for key, value in (("sha256", fx.sha("x")), ("frames", 8), ("bytes", 1), ("ref", "w-other")):
                with self.subTest(case=name, key=key):
                    a, raw, plan, receipt = matched()
                    receipt["windows"][name][key] = value
                    self.blocked(assess(a, raw, plan, receipt), "pair.raw_window_mismatch")
        for key, value in (("frames", True), ("bytes", 300.0), ("sha256", None)):
            a, raw, plan, receipt = matched()
            receipt["windows"]["idle"][key] = value
            self.blocked(assess(a, raw, plan, receipt), "lifecycle.missing_evidence")

    def test_collection_receipt(self):
        for key, value, reason in (("files", 7, "lifecycle.collection_mismatch"),
                                   ("bytes", 4097, "lifecycle.collection_mismatch"),
                                   ("sha256", fx.sha("other"), "lifecycle.collection_mismatch"),
                                   ("files", True, "lifecycle.missing_evidence"),
                                   ("bytes", 4096.0, "lifecycle.missing_evidence")):
            with self.subTest(key=key, value=value):
                a, raw, plan, receipt = matched()
                receipt["collection"][key] = value
                r = self.blocked(assess(a, raw, plan, receipt), reason)
                self.assertNotIn("lifecycle.unsafe_transition", r["reasons"])

    def test_receipt_shape(self):
        bad = []
        for key in bound.RECEIPT:
            receipt = matched()[3]
            del receipt[key]
            bad.append(receipt)
        for edit in (lambda r: r.update(schema="vm0a-receipt/0"), lambda r: r.update(extra=[]),
                     lambda r: r["windows"].pop("idle"),
                     lambda r: r["windows"].update(third=dict(r["windows"]["idle"])),
                     lambda r: r["windows"]["erofs"].update(ref=r["windows"]["idle"]["ref"]),
                     lambda r: r["windows"]["idle"].update(extra=1),
                     lambda r: r.update(plan_sha256="0" * 63)):
            receipt = matched()[3]
            edit(receipt)
            bad.append(receipt)
        for receipt in bad + [None, {}, [], "receipt"]:
            a, raw, plan, _ = matched()
            self.blocked(assess(a, raw, plan, receipt), "lifecycle.missing_evidence")

    def test_extra_missing_or_malformed_private_windows(self):
        a, raw, plan, receipt = matched()
        keys = sorted(raw)
        variants = [dict(raw, unused=[]), {keys[0]: raw[keys[0]]}, None, [], "raw",
                    dict(raw, **{keys[0]: []}), dict(raw, **{keys[0]: raw[keys[0]] + [b""]}),
                    dict(raw, **{keys[0]: [bytearray(x) for x in raw[keys[0]]]}),
                    dict(raw, **{keys[0]: raw[keys[0]][:-1] + [b"x" * (1 << 21)]})]
        for variant in variants:
            r = self.blocked(assess(a, variant, plan, receipt))
            self.assertTrue({"pair.raw_window_mismatch", "lifecycle.case_failed"} & set(r["reasons"]))

    def test_cross_attempt_replay(self):
        a, raw, plan, receipt = matched()
        other_plan, other_receipt = references(attempt_id="a0002")
        self.blocked(assess(a, raw, plan, other_receipt), "lifecycle.contradictory")
        self.blocked(assess(a, raw, other_plan, other_receipt), "lifecycle.contradictory")
        swapped = copy.deepcopy(receipt)
        w = swapped["windows"]
        w["idle"], w["erofs"] = receipt["windows"]["erofs"], receipt["windows"]["idle"]
        self.blocked(assess(a, raw, plan, swapped), "pair.raw_window_mismatch")
        keys = sorted(raw)
        crossed = {keys[0]: raw[keys[1]], keys[1]: raw[keys[0]]}
        self.blocked(assess(a, crossed, plan, receipt))

    def test_mixed_inputs_without_retroactive_authorization(self):
        """A coherent substitute collected after a reservation mismatch stays unauthorized."""
        obs, raw = fx.stages()
        c = obs[7]
        c["source_epoch"] = c["startup"]["listener"]["epoch"] = 43
        for i in (1, 3):
            c["cut"]["actions"][i]["result"]["conns"][0]["epoch"] = 43
        a, _ = fx.attempt(obs)
        plan, receipt = references()
        r = self.blocked(assess(a, raw, plan, receipt), "lifecycle.contradictory")
        self.assertIn("lifecycle.unsafe_transition", r["reasons"])
        self.assertEqual(r["collection"], "BLOCKED")


class Results(Common):
    def test_local_failures_and_incomplete_attempts_block(self):
        a, raw, plan, receipt = matched()
        a["observations"][-1]["refs"].pop()
        self.blocked(assess(a, raw, plan, receipt), "lifecycle.preservation_incomplete")
        a, raw = fx.attempt(preserve=False)
        r = self.blocked(assess(a, raw, *references()), "lifecycle.missing_evidence")
        self.assertEqual(r["collection"], "BLOCKED")
        for bad in (None, {}, [], "attempt"):
            self.blocked(assess(bad, raw, *references()))

    def test_result_never_aliases_the_input(self):
        args = matched()
        r = bound.assess(*args)
        r["preserve"].clear()
        r["cases"]["idle"]["reasons"].append("changed")
        self.assertEqual(bound.assess(*args)["status"], "COMPLETE_PENDING_REVIEW")

    def test_no_raw_data_or_identifiers_in_summaries(self):
        obs, raw = fx.stages()
        frames = fx.canary_frames("erofs", fd_path=f"/ro/{MARKERS[0]}".encode(),
                                  env=(b"PATH=/", f"K={MARKERS[1]}".encode()))
        c = obs[7]
        raw[c["case_attempt_id"]] = frames
        c["window"] = fx.window(frames, c["window"]["ref"])
        c["guest_report"] = {"stdout": MARKERS[2], "runtime_verified": True, "advance": True}
        a, _ = fx.attempt(obs)
        plan, receipt = references(frames={"erofs": frames})
        good = bound.assess(a, raw, plan, receipt)
        self.assertEqual(good["status"], "COMPLETE_PENDING_REVIEW")
        bad = bound.assess(a, raw, plan, references()[1])
        for r in (good, bad):
            text = json.dumps(summary.summarize(r))
            for secret in MARKERS + ("/ro/", fx.VM_ID, fx.NONCE, fx.HOST_KEY, "a0001",
                                     receipt["windows"]["erofs"]["sha256"], plan["approval_sha256"]):
                self.assertNotIn(secret, text)
        self.assertIn(MARKERS[1].encode(), b"".join(frames))   # it was really in the private bytes

    def test_value_mutations_of_plan_and_receipt_never_pass(self):
        """Every leaf replaced by an odd value: no exception, never COMPLETE."""
        def leaves(node, path=()):
            items = node.items() if type(node) is dict else enumerate(node) if type(node) is list else ()
            found = []
            for k, v in items:
                found.append(path + (k,))
                found += leaves(v, path + (k,))
            return found
        plan, receipt = references()
        count = 0
        for which, doc in (("plan", plan), ("receipt", receipt)):
            for path in leaves(doc):
                for value in (None, True, -1, "x", [], {}):
                    a, raw, p, r = matched()
                    target = p if which == "plan" else r
                    node = target
                    for key in path[:-1]:
                        node = node[key]
                    if bound.same(node[path[-1]], value):
                        continue
                    node[path[-1]] = value
                    if which == "plan":
                        r["plan_sha256"] = digest(p)          # even a consistent receipt cannot help
                    result = assess(a, raw, p, r)
                    self.check(result)
                    self.assertEqual(result["status"], "BLOCKED", (which, path, value))
                    count += 1
        self.assertGreater(count, 200)


class Static(unittest.TestCase):
    def test_new_modules_have_no_side_effects_and_stay_separate(self):
        forbidden = {"subprocess", "socket", "shutil", "os", "urllib", "http", "ssl", "ctypes",
                     "multiprocessing", "threading", "asyncio", "signal", "tempfile", "select"}
        calls = {"open", "system", "popen", "unlink", "rmtree", "remove", "rename", "kill",
                 "write_text", "write_bytes", "mkdir", "connect", "bind", "listen", "send", "recv",
                 "eval", "exec", "__import__"}
        for name in ("bound", "roles"):
            tree = ast.parse((ROOT / "lab" / "vm0" / f"{name}.py").read_text())
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported |= {a.name for a in node.names}
                elif isinstance(node, ast.ImportFrom):
                    imported |= {node.module or ""} | {f"{node.module}.{a.name}" for a in node.names}
                elif isinstance(node, ast.Call):
                    f = node.func
                    called = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                    self.assertNotIn(called, calls, (name, node.lineno))
            self.assertFalse({i.split(".")[0] for i in imported} & forbidden, name)
            other = "roles" if name == "bound" else "bound"
            self.assertFalse(any(i.endswith(other) for i in imported), "the experiments stay separate")


if __name__ == "__main__":
    unittest.main()
