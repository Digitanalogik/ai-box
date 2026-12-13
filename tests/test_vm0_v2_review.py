"""Cross-checks for the W02 v2 delivery. Synthetic records only."""
import unittest

from lab.vm0 import bound, lifecycle, roles
from tests.test_vm0_bound import matched
from tests.test_vm0_bound_prefix import gate, ownership
from tests.test_vm0_roles import prestart, poststart, expect


class ReviewBinding(unittest.TestCase):
    def test_internal_stage_and_cut_are_opaque_after_local_failure(self):
        for v in ([], {}, 1, -1, True, 1.5):
            for key in ("stage", "actions"):
                with self.subTest(key=key, v=v):
                    a, w, p, r = matched()
                    case = a["observations"][6]
                    if key == "stage":
                        a["observations"][2]["stage"] = v
                    else:
                        case["cut"]["actions"] = v
                    result = bound.assess(a, w, p, r)
                    self.assertEqual(result["status"], "BLOCKED")
                    self.assertFalse(result["preserved"])
                    self.assertEqual(result["next_actions"], [{"verb": "PRESERVE"}])

    def test_preservation_sequences_must_be_integers(self):
        for v in (True, 1.0):
            a, w, p, r = matched()
            a["observations"][-1]["refs"][0]["seq"] = v
            self.assertEqual(lifecycle.validate(a, w)["status"], "BLOCKED")
            self.assertEqual(bound.assess(a, w, p, r)["status"], "BLOCKED")

    def test_collection_requires_exactly_the_current_evidence(self):
        a, w, p, r = matched()
        for change in ({"raw": dict(w, unrelated=[])},
                       {"captures": dict(r["windows"], unrelated={})},
                       {"pending": {"case": "idle"}}):
            with self.subTest(field=next(iter(change))):
                result = gate(8, ownership=ownership(), **change)
                self.assertEqual(result["next_actions"], [{"verb": "PRESERVE"}])
                self.assertEqual(result["purposes"], [])
        self.assertNotEqual(gate(7, captures=r["windows"])["status"], "ALLOW")

    def test_local_preservation_and_no_live_capability(self):
        self.assertEqual(gate(9)["next_actions"], [{"verb": "PRESERVE"}])
        self.assertFalse(gate(8, ownership=ownership())["live_collection_authorized"])

    def test_bound_diagnostics_are_specific(self):
        a, w, p, r = matched()
        self.assertIn("bound.plan_missing", bound.assess(a, w, None, r)["reasons"])
        r["windows"]["idle"]["bytes"] += 1
        self.assertIn("bound.window_unbound", bound.assess(a, w, p, r)["reasons"])
        self.assertIn("bound.collection_unauthorized", bound.assess(a, w, p, r)["reasons"])


class ReviewRoles(unittest.TestCase):
    def test_one_receive_observation_uses_one_timestamp(self):
        for t in (42, 2099, 2101):
            post = poststart()
            post["first_frame"]["sender"]["t_ns"] = t
            self.assertEqual(roles.check_poststart(post, prestart(), expect())["status"], "BLOCKED")

    def test_an_active_transfer_needs_two_distinct_pids(self):
        pre = prestart()
        pre["sandbox"]["pid"] = pre["transfer"]["to"]["pid"] = pre["connector"]["pid"]
        self.assertEqual(roles.check_prestart(pre, expect())["status"], "BLOCKED")

    def test_summary_never_forwards_unlisted_check_names(self):
        bogus = {"checks": {"PRIVATE": True, **{str(i): False for i in range(500)}}}
        self.assertEqual(roles.summarize(bogus)["checks"], {})
        self.assertTrue(roles.summarize(roles.check_prestart(prestart(), expect()))["checks"])

    def test_lifetime_mismatch_is_not_silence(self):
        post = poststart()
        post["first_frame"]["sender"]["start_ticks"] += 1
        self.assertIn("roles.pid_reused", roles.check_poststart(post, prestart(), expect())["reasons"])
