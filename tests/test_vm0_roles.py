"""Connector, declared transfer and event producer. Synthetic process records only.

This experiment is separate from the final binding fixture. Nothing here is a
live measurement; the records model what a future controller would observe.
"""
import copy
import json
import unittest

from lab.vm0 import fixtures as fx, roles
from lab.vm0.reasons import REASONS

RUNSC = fx.sha("runsc")
SENTRY = fx.sha("gvisor-bin/gvisor_sentry")
RID = fx.CASES["erofs"]["cid"]
INVARIANTS = {"runtime_verified": False, "live_verified": False, "advance": False,
              "release_enabled": False, "completeness": "UNPROVEN"}


def proc(pid, ticks, exe, t_ns, uid=0, boot="boot-0001"):
    return {"boot_id": boot, "pid": pid, "start_ticks": ticks, "uid": uid, "exe_sha256": exe, "t_ns": t_ns}


def expect(**edit):
    e = {"boot_id": "boot-0001", "uid": 0, "runtime_id": RID, "connector_sha256": RUNSC,
         "producer_sha256": SENTRY}
    e.update(edit)
    return e


def prestart():
    """runsc connects and handshakes, then the sandbox exists and receives the descriptor."""
    conn = proc(4100, 51000, RUNSC, 1000)
    box = proc(4123, 51020, SENTRY, 1300)
    return {"source": "controller", "runtime_id": RID, "connector": conn,
            "handshake": {"version": 1, "t_ns": 1100}, "sandbox": box,
            "transfer": {"declared": True, "from": {k: conn[k] for k in roles.LIFETIME},
                         "to": {k: box[k] for k in roles.LIFETIME}, "t_ns": 1400},
            "frames_before_start": 0, "workload_started": False}


def poststart(sender=None, t_ns=2100):
    pre = prestart()
    return {"source": "controller", "runtime_id": RID, "start_t_ns": 2000,
            "first_frame": {"t_ns": t_ns, "sender": sender or dict(pre["sandbox"], t_ns=t_ns)},
            "frames": 11}


class Common(unittest.TestCase):
    def check(self, r):
        for key, value in INVARIANTS.items():
            self.assertEqual(r[key], value, key)
        self.assertTrue(all(code in REASONS for code in r["reasons"]))
        self.assertTrue(all(type(v) is bool for v in r["checks"].values()))
        return r

    def pre(self, obs, status, reason=None, e=None):
        r = self.check(roles.check_prestart(obs, e or expect()))
        self.assertEqual(r["status"], status, r["reasons"])
        if reason:
            self.assertIn(reason, r["reasons"])
        return r

    def post(self, obs, status, reason=None, pre=None, e=None):
        r = self.check(roles.check_poststart(obs, pre or prestart(), e or expect()))
        self.assertEqual(r["status"], status, r["reasons"])
        if reason:
            self.assertIn(reason, r["reasons"])
        return r


class DeclaredTransfer(Common):
    def test_only_the_declared_transfer_attributes_the_producer(self):
        r = self.pre(prestart(), "BOUND")
        self.assertTrue(all(r["checks"].values()))
        r = self.post(poststart(), "ATTRIBUTED")
        self.assertTrue(all(r["checks"].values()))

    def test_pre_start_and_post_start_are_separate_results(self):
        pre = roles.check_prestart(prestart(), expect())
        self.assertNotIn("sender_observed", pre["checks"])
        post = roles.check_poststart(poststart(), prestart(), expect())
        self.assertIn("prestart", post["checks"])
        self.assertNotIn("transfer", post["checks"])


class Rejected(Common):
    def test_connector_alone(self):
        obs = prestart()
        obs["sandbox"] = obs["transfer"] = None
        self.pre(obs, "INCONCLUSIVE", "startup.missing_evidence")
        conn = prestart()["connector"]
        r = self.post(poststart(sender=dict(conn, t_ns=2100)), "BLOCKED", "startup.peer_unbound")
        self.assertFalse(r["checks"]["not_connector"])

    def test_wrong_sender_with_the_same_uid(self):
        r = self.post(poststart(sender=proc(4200, 51500, fx.sha("other"), 2100)), "BLOCKED",
                      "startup.peer_unbound")
        self.assertFalse(r["checks"]["same_lifetime"] or r["checks"]["producer_binary"])
        r = self.post(poststart(sender=proc(4200, 51500, SENTRY, 2100)), "BLOCKED", "startup.peer_unbound")
        self.assertTrue(r["checks"]["producer_binary"])        # the right binary, another process
        self.assertFalse(r["checks"]["same_lifetime"])

    def test_reused_pid_from_another_lifetime(self):
        for edit in ({"start_ticks": 60000}, {"boot_id": "boot-0002"}):
            sender = dict(prestart()["sandbox"], t_ns=2100, **edit)
            r = self.post(poststart(sender=sender), "BLOCKED", "startup.peer_unbound")
            self.assertFalse(r["checks"]["same_lifetime"])

    def test_unbound_handoff(self):
        edits = [lambda o: o["transfer"].update(declared=False),
                 lambda o: o["transfer"]["to"].update(pid=4999),
                 lambda o: o["transfer"]["to"].update(start_ticks=1),
                 lambda o: o["transfer"]["from"].update(pid=4123, start_ticks=51020),
                 lambda o: o["transfer"].update(t_ns=1200),           # before the sandbox existed
                 lambda o: o["transfer"].pop("declared")]
        for edit in edits:
            obs = prestart()
            edit(obs)
            self.pre(obs, "BLOCKED", "startup.peer_unbound")
            self.post(poststart(), "BLOCKED", "pair.startup_blocked", pre=obs)
        obs = prestart()
        obs["transfer"] = None
        self.pre(obs, "INCONCLUSIVE", "startup.missing_evidence")

    def test_missing_sender_observation(self):
        for frame in (None, {"t_ns": 2100}, {"t_ns": 2100, "sender": {"pid": 4123}}):
            obs = poststart()
            obs["first_frame"] = frame
            self.post(obs, "INCONCLUSIVE", "startup.missing_evidence")
        obs = poststart()
        obs["frames"] = 0
        self.post(obs, "INCONCLUSIVE", "startup.missing_evidence")

    def test_events_only_after_the_workload_start(self):
        self.post(poststart(t_ns=2000), "BLOCKED", "lifecycle.out_of_order")
        self.post(poststart(t_ns=1999), "BLOCKED", "lifecycle.out_of_order")
        obs = prestart()
        obs["frames_before_start"] = 1
        self.pre(obs, "BLOCKED", "lifecycle.out_of_order")
        obs = prestart()
        obs["workload_started"] = True
        self.pre(obs, "BLOCKED", "lifecycle.out_of_order")
        obs = prestart()
        obs["sandbox"]["t_ns"] = 1050                     # the sandbox before the handshake
        self.pre(obs, "BLOCKED", "lifecycle.out_of_order")

    def test_sentry_check_is_not_replaced_by_a_runsc_check(self):
        obs = prestart()
        obs["sandbox"]["exe_sha256"] = RUNSC
        self.pre(obs, "BLOCKED", "startup.peer_unbound")
        obs = prestart()
        obs["connector"]["exe_sha256"] = SENTRY
        self.pre(obs, "BLOCKED", "startup.peer_unbound")
        self.pre(prestart(), "INCONCLUSIVE", "startup.missing_evidence",
                 e=expect(producer_sha256=RUNSC))       # one digest cannot name both roles
        obs = prestart()
        obs["sandbox"] = dict(obs["connector"])           # one process in both roles
        obs["transfer"]["to"] = dict(obs["transfer"]["from"])
        self.pre(obs, "BLOCKED", "startup.peer_unbound")

    def test_self_reports_and_cross_attempt_records(self):
        for source in ("sandbox", "guest", "workload"):
            obs = prestart()
            obs["source"] = source
            self.pre(obs, "BLOCKED", "lifecycle.untrusted_source")
            post = poststart()
            post["source"] = source
            self.post(post, "BLOCKED", "lifecycle.untrusted_source")
        obs = prestart()
        obs["runtime_id"] = fx.CASES["idle"]["cid"]
        self.pre(obs, "BLOCKED", "lifecycle.contradictory")
        post = poststart()
        post["runtime_id"] = fx.CASES["idle"]["cid"]
        self.post(post, "BLOCKED", "lifecycle.contradictory")
        self.pre(prestart(), "BLOCKED", "startup.peer_unbound", e=expect(boot_id="boot-0002"))


class Legacy(Common):
    def test_single_peer_fixture_is_test_data(self):
        peer = fx.startup("erofs")["listener"]["peer"]
        r = self.check(roles.from_legacy_peer(peer))
        self.assertEqual((r["status"], r["checks"]), ("INCONCLUSIVE", {"roles_separable": False}))
        legacy = {"source": "controller", "runtime_id": RID, "peer": peer}
        self.pre(legacy, "INCONCLUSIVE", "startup.missing_evidence")


class Robustness(Common):
    def test_odd_values_never_bind(self):
        values = (None, True, False, -1, 0, 1.5, "x", [], {}, [[]], 2 ** 70)
        count = 0
        base = prestart()
        for key in base:
            for value in values:
                obs = copy.deepcopy(base)
                obs[key] = value
                if obs == base:
                    continue
                r = self.check(roles.check_prestart(obs, expect()))
                self.assertNotEqual(r["status"], "BOUND", (key, value))
                count += 1
        for role in ("connector", "sandbox"):
            for key in roles.IDENTITY:
                for value in values:
                    obs = copy.deepcopy(base)
                    obs[role][key] = value
                    if obs == base:
                        continue
                    r = self.check(roles.check_prestart(obs, expect()))
                    self.assertNotEqual(r["status"], "BOUND", (role, key, value))
                    post = poststart()
                    post["first_frame"]["sender"][key] = value
                    if key != "t_ns":
                        self.assertNotEqual(roles.check_poststart(post, prestart(), expect())["status"],
                                            "ATTRIBUTED", (key, value))
                    count += 1
        for value in values:
            self.check(roles.check_prestart(base, value))
            self.check(roles.check_poststart(poststart(), base, value))
            self.check(roles.check_poststart(value, base, expect()))
        self.assertGreater(count, 150)

    def test_summary_has_no_identities_or_raw_values(self):
        obs = prestart()
        obs["sandbox"]["exe_sha256"] = RUNSC
        for r in (roles.check_prestart(prestart(), expect()), roles.check_prestart(obs, expect()),
                  roles.check_poststart(poststart(), prestart(), expect()),
                  {"status": "SYNTH-ROLE-MARK", "checks": {"x": "SYNTH-ROLE-MARK", "y" * 40: True},
                   "reasons": ["SYNTH-ROLE-MARK"]}):
            s = roles.summarize(r)
            text = json.dumps(s)
            for secret in ("4123", "4100", "51020", "boot-0001", RUNSC, SENTRY, RID, "SYNTH-ROLE-MARK"):
                self.assertNotIn(secret, text)
            self.assertTrue(set(s) == {"status", "checks", "reasons"} | set(INVARIANTS))


if __name__ == "__main__":
    unittest.main()
