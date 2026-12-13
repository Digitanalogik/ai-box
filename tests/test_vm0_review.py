"""Offline regression tests added during W02 review. No launcher or guest."""
import unittest

from lab.vm0 import doubles, fixtures as fx, lifecycle
from lab.vm0.strict import digest


def evaluate(obs):
    a, raw = fx.attempt(obs, preserve=False)
    return lifecycle.validate(a, raw)


def verbs(r):
    return [action["verb"] for action in r["next_actions"]]


class Preservation(unittest.TestCase):
    def test_partial_failures_request_preservation_only(self):
        for kind in ("missing", "guest", "peer", "changed", "misordered"):
            with self.subTest(kind=kind):
                obs = fx.stages()[0][:7]
                case = obs[-1]
                if kind == "missing":
                    del case["runtime_id"]
                elif kind == "guest":
                    case["source"] = "guest"
                elif kind == "peer":
                    case["startup"]["listener"]["peer"]["exe_sha256"] = fx.sha("other")
                elif kind == "changed":
                    case["hashes"]["after"] = fx.sha("other")
                else:
                    del obs[5]
                r = evaluate(obs)
                self.assertEqual((r["status"], verbs(r)), ("BLOCKED", ["PRESERVE"]))
                self.assertEqual(r["collection"], "NOT_STARTED")
                self.assertFalse(any("name" in action for action in r["next_actions"]))

    def test_replay_rejects_late_collection_but_keeps_its_digest(self):
        for source in ("controller", "guest"):
            with self.subTest(source=source):
                obs = fx.stages()[0]
                obs[6]["source"] = "guest"
                obs = obs[:7] + [dict(obs[8], source=source, seq=8)]
                r = evaluate(obs)
                self.assertIn("lifecycle.unsafe_transition", r["reasons"])
                self.assertEqual(r["preserve"][-1]["sha256"], digest(obs[-1]))
                self.assertEqual(verbs(r), ["PRESERVE"])
                self.assertEqual(r["collection"], "BLOCKED")
                r = evaluate(obs + [fx.preservation(obs)])
                self.assertTrue(r["preserved"])
                self.assertEqual((r["status"], verbs(r)), ("BLOCKED", []))

    def test_double_terminal_even_with_bad_collection_reply(self):
        def guest(o):
            o.update(source="guest")
        r, host, o = doubles.drive({("case", "idle"): guest, "collection": guest})
        self.assertEqual([x["verb"] for x in host.calls][6:], ["RUN_CASE", "PRESERVE"])
        self.assertEqual((r["status"], r["preserved"], verbs(r)), ("BLOCKED", True, []))
        self.assertEqual(o[-1]["refs"], fx.refs(o[:-1]))

    def test_success_collects_once_and_only_by_id(self):
        result, host, _ = doubles.drive()
        self.assertEqual([a for a in host.calls if a["verb"] == "COLLECT"],
                         [{"verb": "COLLECT", "id": fx.VM_ID}])
        self.assertEqual(host.calls[-1]["verb"], "PRESERVE")
        self.assertEqual(result["status"], "COMPLETE_PENDING_REVIEW")
        self.assertFalse(result["release_enabled"])

    def test_malformed_collection_never_retried(self):
        r, host, _ = doubles.drive({"collection": lambda o: o.update(source="guest")})
        self.assertEqual([x["verb"] for x in host.calls][-2:], ["COLLECT", "PRESERVE"])
        self.assertEqual(r["collection"], "BLOCKED")
        self.assertEqual(verbs(r), [])


if __name__ == "__main__":
    unittest.main()
