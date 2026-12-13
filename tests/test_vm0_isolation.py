"""Network isolation evidence. Synthetic records only; nothing touches a network."""
import copy
import unittest

from lab.vm0 import fixtures
from lab.vm0.isolation import check

EXPECT = {"id": fixtures.VM_ID, "inet_mac": fixtures.INET, "mgmt_mac": fixtures.MGMT,
          "host_key_fp": fixtures.HOST_KEY}


def isolation():
    return copy.deepcopy(fixtures.stages()[0][4])


class Isolation(unittest.TestCase):
    def verdict(self, edit, status, reason):
        obs = isolation()
        edit(obs)
        r = check(obs, EXPECT)
        self.assertEqual(r["status"], status, r["reasons"])
        self.assertIn(reason, r["reasons"])

    def test_isolated_only_with_complete_evidence(self):
        self.assertEqual(check(isolation(), EXPECT), {"status": "ISOLATED", "reasons": []})

    def test_negative_results_without_meaning_are_insufficient(self):
        for result, reason in (("missing_tool", "isolation.missing_tool"),
                               ("dns_error", "isolation.dns_error"),
                               ("tls_error", "isolation.tls_error"),
                               ("timeout", "isolation.ambiguous_negative"),
                               ("exit_7", "isolation.ambiguous_negative"),
                               (["ENETUNREACH"], "isolation.ambiguous_negative")):
            self.verdict(lambda o, r=result: o["after"]["probes"][0].update(result=r), "INCONCLUSIVE", reason)
        self.verdict(lambda o: [p.update(transport_rc=255) for p in o["after"]["probes"]],
                     "INCONCLUSIVE", "isolation.transport_error")
        self.verdict(lambda o: o["after"]["probes"][1].update(transport_rc=None),
                     "INCONCLUSIVE", "isolation.missing_evidence")
        self.verdict(lambda o: o["after"]["probes"][0].update(target="name"),
                     "INCONCLUSIVE", "isolation.name_target")

    def test_positive_control_before_the_cut(self):
        self.verdict(lambda o: o["before"]["probes"][1].update(result="ENETUNREACH"),
                     "INCONCLUSIVE", "isolation.no_positive_control")
        self.verdict(lambda o: o["before"]["probes"][0].update(transport_rc=255),
                     "INCONCLUSIVE", "isolation.no_positive_control")
        self.verdict(lambda o: o["before"].update(probes=o["before"]["probes"][:1]),
                     "INCONCLUSIVE", "isolation.family_missing")
        self.verdict(lambda o: o.update(before={}), "INCONCLUSIVE", "isolation.missing_evidence")

    def test_both_families_need_host_side_evidence(self):
        self.verdict(lambda o: o["after"]["host"]["paths"].pop("ipv6"), "INCONCLUSIVE", "isolation.family_missing")
        self.verdict(lambda o: o["after"].update(probes=o["after"]["probes"][:1]),
                     "INCONCLUSIVE", "isolation.family_missing")
        self.verdict(lambda o: o["after"]["host"]["paths"]["ipv6"].update(forwarding=True),
                     "FAILED", "isolation.route_present")
        self.verdict(lambda o: o["after"]["host"]["paths"]["ipv4"].update(forwarding=None),
                     "INCONCLUSIVE", "isolation.family_missing")
        self.verdict(lambda o: o["after"]["host"].update(link="up"), "INCONCLUSIVE", "isolation.link_not_down")
        self.verdict(lambda o: o["after"]["host"].update(mac=fixtures.MGMT), "INCONCLUSIVE",
                     "isolation.link_not_down")
        self.verdict(lambda o: o["cut"].update(rc=1), "INCONCLUSIVE", "isolation.link_not_down")
        self.verdict(lambda o: o["after"]["host"].update(source="controller"), "INCONCLUSIVE",
                     "isolation.untrusted_source")
        self.verdict(lambda o: o["cut"].update(source="guest"), "INCONCLUSIVE", "isolation.untrusted_source")

    def test_management_channel_must_stay_healthy_and_separate(self):
        self.verdict(lambda o: o["after"]["management"].update(transport_rc=255), "INCONCLUSIVE",
                     "isolation.management_unhealthy")
        self.verdict(lambda o: o["after"]["management"].update(host_key_fp="SHA256:" + "C" * 43),
                     "INCONCLUSIVE", "isolation.management_unhealthy")
        self.verdict(lambda o: o["after"]["management"].update(mac=fixtures.INET), "INCONCLUSIVE",
                     "isolation.channel_not_separate")
        r = check(isolation(), dict(EXPECT, mgmt_mac=fixtures.INET))
        self.assertIn("isolation.channel_not_separate", r["reasons"])

    def test_remaining_connectivity_is_a_failure(self):
        self.verdict(lambda o: o["after"]["probes"][1].update(result="connected"), "FAILED",
                     "isolation.contradictory")
        self.verdict(lambda o: (o["after"]["probes"][0].update(result="connected"),
                                o["after"]["host"].update(link="up")), "FAILED", "isolation.still_connected")

    def test_malformed_evidence(self):
        for obs in (None, {}, dict(isolation(), extra=1), dict(isolation(), stage="other")):
            self.assertEqual(check(obs, EXPECT)["status"], "INCONCLUSIVE")
        r = check(isolation(), dict(EXPECT, id=fixtures.OTHER_ID))
        self.assertIn("isolation.missing_evidence", r["reasons"])
        dup = isolation()
        dup["after"]["probes"].append(dict(dup["after"]["probes"][0]))
        self.assertIn("isolation.missing_evidence", check(dup, EXPECT)["reasons"])


if __name__ == "__main__":
    unittest.main()
