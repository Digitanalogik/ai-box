"""VM-0a v2 prefix model: what a controller may do next, in time order.

Reservation first, allocation right after CREATE, a capture receipt after each
case and a fresh ownership check before the single collection. Everything is
synthetic data; nothing is executed.
"""
import copy
import json
import unittest

from lab.vm0 import fixtures as fx
from lab.vm0.bound import CASE_PURPOSES, PRESTART, prefix_gate
from lab.vm0.distribution import PURPOSES
from lab.vm0.strict import digest

INVARIANTS = {"runtime_verified": False, "release_enabled": False, "advance": False,
              "recommend_vm1": False, "completeness": "UNPROVEN", "label": "SIMULATED"}


def reservation(attempt_id=fx.ATTEMPT):
    """T0: reserved before any request. No VM ID or host key exists yet."""
    cases = {}
    for name in ("idle", "erofs"):
        key = f"{fx.ATTEMPT}-{name}"
        cases[name] = {"case_attempt_id": key, "runtime_id": fx.CASES[name]["cid"],
                       "source_epoch": fx.CASES[name]["epoch"], "endpoint": fx.endpoint(name),
                       "window_ref": "w-" + key}
    return {"schema": "vm0a-plan/1", "attempt_id": attempt_id, "owner_nonce": fx.NONCE,
            "planned_name": "vm0a-" + attempt_id, "approval_sha256": digest(fx.approval()),
            "target_sha256": fx.sha("canary"), "cases": cases}


def allocation(vm=fx.VM_ID, key=fx.HOST_KEY):
    """T1: recorded by the controller right after CREATE."""
    return {"vm_id": vm, "host_key_fp": key}


def capture(name, frames=None):
    """T2: the capture adapter's receipt, computed only after capture."""
    return fx.window(frames or fx.canary_frames(name), f"w-{fx.ATTEMPT}-{name}")


def ownership(after_seq=8, **edit):
    """T3: a fresh ownership check after the second case."""
    rec = {"schema": "vm0a-ownership/1", "vm_id": fx.VM_ID, "owner_nonce": fx.NONCE,
           "host_key_fp": fx.HOST_KEY, "after_seq": after_seq}
    rec.update(edit)
    return rec


def gate(n, observations=None, raw=None, **kw):
    obs, frames = fx.stages()
    obs = observations if observations is not None else obs
    a, _ = fx.attempt(observations=obs[:n], preserve=False)
    kw.setdefault("allocation", allocation() if n >= 2 else None)
    if n >= 7:
        kw.setdefault("captures", {"idle": capture("idle")} if n == 7 else
                      {"idle": capture("idle"), "erofs": capture("erofs")})
    args = (a, raw if raw is not None else frames, kw.pop("reservation", reservation()))
    before = copy.deepcopy((args, kw))
    out = prefix_gate(*args, **kw)
    assert before == (args, kw), "prefix_gate changed its input"
    return out


def verbs(g):
    return [a["verb"] for a in g["next_actions"]]


class Common(unittest.TestCase):
    def check(self, g):
        for key, value in INVARIANTS.items():
            self.assertEqual(g[key], value, key)
        self.assertEqual(g["destructive_actions"], 0)
        self.assertTrue(set(g["purposes"]) <= set(PURPOSES))
        self.assertNotIn("cleanup", g["purposes"])
        return g

    def stopped(self, g, reason=None):
        self.check(g)
        self.assertEqual((g["status"], g["next_actions"], g["purposes"]),
                         ("BLOCKED", [{"verb": "PRESERVE"}], []))
        if reason:
            self.assertIn(reason, g["reasons"])
        return g


class Timeline(Common):
    def test_happy_prefixes(self):
        expected = [("ALLOW", ["LOOKUP_ABSENT"], []), ("ALLOW", ["CREATE"], []),
                    ("ALLOW", ["INVENTORY"], []), ("ALLOW", ["CHECK_MANAGEMENT"], []),
                    ("ALLOW", ["CUT_AND_VERIFY_ISOLATION"], []), ("ALLOW", ["PREFLIGHT"], []),
                    ("ALLOW", ["RUN_CASE"], list(PRESTART)), ("ALLOW", ["RUN_CASE"], list(PRESTART)),
                    ("HOLD", [], []), ("ALLOW", ["PRESERVE"], [])]
        for n, (status, v, purposes) in enumerate(expected):
            with self.subTest(prefix=n):
                g = self.check(gate(n))
                self.assertEqual((g["status"], verbs(g), g["purposes"]), (status, v, purposes))
        names = [gate(n)["next_actions"][0].get("name") for n in (0, 1)]
        self.assertEqual(names, ["vm0a-a0001", "vm0a-a0001"])
        self.assertTrue(all("name" not in a for n in range(2, 10) for a in gate(n)["next_actions"]))

    def test_reservation_comes_first(self):
        for bad in (None, {}, "plan", dict(reservation(), vm_id=fx.VM_ID),       # allocation at T0
                    dict(reservation(), schema="vm0a-plan/2"), dict(reservation(), extra=1)):
            self.stopped(gate(0, reservation=bad), "lifecycle.missing_evidence")
        self.stopped(gate(0, reservation=reservation("a0002")), "lifecycle.contradictory")

    def test_allocation_is_bound_before_anything_after_create(self):
        g = self.check(gate(2, allocation=None))
        self.assertEqual((g["status"], g["next_actions"], g["gates"]["allocation"]), ("HOLD", [], "MISSING"))
        self.stopped(gate(2, allocation=allocation(vm=fx.OTHER_ID)), "lifecycle.id_changed")
        self.stopped(gate(4, allocation=allocation(key="SHA256:" + "Q" * 43)), "lifecycle.host_key_mismatch")
        for bad in ({}, {"vm_id": fx.VM_ID}, allocation(vm=True), dict(allocation(), extra=1), "x"):
            self.stopped(gate(3, allocation=bad), "lifecycle.missing_evidence")


class Preflight(Common):
    def pending(self, edit=None):
        p = {"approval": fx.approval(), "manifest": fx.manifest()}
        if edit:
            edit(p)
        return p

    def test_matching_distribution_allows_only_version_and_metadata(self):
        g = self.check(gate(5, pending=self.pending()))
        self.assertEqual((g["status"], g["purposes"]), ("ALLOW", ["version", "metadata"]))

    def test_a_preflight_failure_leaves_no_runtime_purpose(self):
        def bad_member(p):
            p["manifest"]["members"][1]["sha256"] = fx.sha("other")

        def other_approval(p):
            p["approval"]["approval_id"] = "appr-0002"      # valid, but not the reserved approval
            p["manifest"]["members"][0]["mode"] = "0755"
        for edit in (bad_member, other_approval, lambda p: p.pop("manifest"), lambda p: p.update(x=1)):
            self.stopped(gate(5, pending=self.pending(edit)))
        obs, raw = fx.stages()
        obs[5]["manifest"]["members"][0]["sha256"] = fx.sha("other")
        obs[5]["invocations"], obs[5]["version_text"], obs[5]["metadata_text"] = [], None, None
        for n in (6, 7, 8, 9):                              # nothing after a failed preflight
            self.stopped(gate(n, observations=obs, raw=raw), "lifecycle.preflight_failed")

    def test_preflight_observation_must_use_the_reserved_approval(self):
        r = reservation()
        r["approval_sha256"] = fx.sha("another approval")
        self.stopped(gate(6, reservation=r), "lifecycle.preflight_failed")


class Start(Common):
    def test_verified_start_opens_the_case(self):
        g = self.check(gate(6, pending={"case": "idle", "startup": fx.startup("idle")}))
        self.assertEqual((g["status"], g["purposes"], g["gates"]["start"]),
                         ("ALLOW", list(CASE_PURPOSES), "READY"))
        self.assertNotIn("start", gate(6)["purposes"])

    def test_an_unverified_start_prevents_the_case(self):
        edits = [lambda s: s["state"].update(status="running"),
                 lambda s: s["state"].update(id="d" * 64),
                 lambda s: s["listener"].update(connections=2),
                 lambda s: s["listener"]["peer"].update(exe_sha256=fx.sha("runsc")),
                 lambda s: s["counters"].update(frames_total=1),
                 lambda s: s["trace_list"].update(sessions=[]),
                 lambda s: s.update(workload_started=True)]
        for edit in edits:
            s = fx.startup("idle")
            edit(s)
            g = self.stopped(gate(6, pending={"case": "idle", "startup": s}), "pair.startup_blocked")
            self.assertEqual(g["gates"]["start"], "BLOCKED")
        self.stopped(gate(6, pending={"case": "erofs", "startup": fx.startup("erofs")}),
                     "lifecycle.out_of_order")
        for bad in (None, {}, {"case": "idle"}, {"case": ["idle"], "startup": fx.startup("idle")}):
            g = gate(6, pending=bad)
            self.assertNotIn("start", g["purposes"])

    def test_start_expectations_come_from_the_reservation(self):
        """A start that is coherent with a substituted ID is still not the reserved one."""
        s = fx.startup("idle")
        s["state"]["id"] = "d" * 64
        r = reservation()
        self.stopped(gate(6, pending={"case": "idle", "startup": s}, reservation=r))
        r["cases"]["idle"]["runtime_id"] = "d" * 64
        self.check(gate(6, pending={"case": "idle", "startup": s}, reservation=r))
        self.assertEqual(gate(6, pending={"case": "idle", "startup": s}, reservation=r)["status"], "ALLOW")


class Capture(Common):
    def test_each_finished_case_needs_its_capture_receipt(self):
        g = self.check(gate(7, captures={}))
        self.assertEqual((g["status"], g["next_actions"], g["gates"]["capture"]), ("HOLD", [], "MISSING"))
        for bad in (capture("erofs"), dict(capture("idle"), sha256=fx.sha("x")),
                    dict(capture("idle"), frames=True), dict(capture("idle"), ref="w-other"), {}, None):
            g = gate(7, captures={"idle": bad})
            self.assertNotEqual(g["status"], "ALLOW", bad)
            self.assertEqual(g["purposes"], [])

    def test_case_reservation_mismatch_stops(self):
        r = reservation()
        r["cases"]["idle"]["source_epoch"] = 9
        self.stopped(gate(7, reservation=r), "lifecycle.contradictory")
        r = reservation()
        r["target_sha256"] = fx.sha("another target")
        self.stopped(gate(7, reservation=r), "pair.different_target")


class Collection(Common):
    def test_fresh_ownership_and_a_matched_pair_allow_one_collection(self):
        g = self.check(gate(8, ownership=ownership()))
        self.assertEqual((g["status"], g["next_actions"]), ("ALLOW", [{"verb": "COLLECT", "id": fx.VM_ID}]))
        self.assertEqual(g["gates"]["ownership"], "FRESH")

    def test_missing_stale_or_foreign_ownership_blocks_collection(self):
        g = self.check(gate(8))
        self.assertEqual((g["status"], g["next_actions"]), ("HOLD", []))
        for bad in (ownership(after_seq=7), ownership(after_seq=True), ownership(vm_id=fx.OTHER_ID),
                    ownership(owner_nonce="2" * 64), ownership(host_key_fp="SHA256:" + "Q" * 43),
                    ownership(schema="vm0a-ownership/0"), dict(ownership(), extra=1), {}, "fresh"):
            self.stopped(gate(8, ownership=bad), "lifecycle.owner_changed")

    def test_no_collection_without_a_matched_local_pair(self):
        obs, raw = fx.stages()
        obs[7]["hashes"]["after"] = fx.sha("changed")
        g = self.stopped(gate(8, observations=obs, raw=raw, ownership=ownership()))
        self.assertNotIn("COLLECT", verbs(g))


class Hostile(Common):
    def test_cross_attempt_replay(self):
        self.stopped(gate(3, allocation=allocation(vm=fx.OTHER_ID)))
        other = fx.canary_frames("idle", cid="d" * 64)
        self.assertNotEqual(gate(7, captures={"idle": capture("idle", other)})["status"], "ALLOW")
        self.stopped(gate(8, ownership=ownership(owner_nonce="9" * 64)))
        obs, raw = fx.stages()
        a2 = reservation("a0002")
        self.stopped(gate(6, reservation=a2))

    def test_odd_values_never_raise_or_open_a_runtime_purpose(self):
        values = (None, True, -1, "x", [], {}, [[]], 1.5)
        count = 0
        for n in (0, 2, 5, 6, 7, 8):
            for field in ("reservation", "allocation", "captures", "pending", "ownership"):
                for value in values:
                    g = self.check(gate(n, **{field: value}))
                    count += 1
                    if field == "reservation":
                        self.assertEqual(g["status"], "BLOCKED")
                    if g["status"] != "ALLOW":
                        self.assertEqual(g["purposes"], [])
                    self.assertNotIn("COLLECT", verbs(g) if field == "ownership" and n == 8 else [])
        self.assertGreater(count, 200)

    def test_gate_output_carries_no_raw_bytes(self):
        frames = fx.canary_frames("idle", env=(b"PATH=/", b"SYNTH-PREFIX-RAW-77aa"))
        obs, raw = fx.stages()
        c = obs[6]
        raw[c["case_attempt_id"]] = frames
        c["window"] = fx.window(frames, c["window"]["ref"])
        g = self.check(gate(7, observations=obs, raw=raw, captures={"idle": capture("idle", frames)}))
        self.assertEqual(g["status"], "ALLOW")
        text = json.dumps(g)
        self.assertNotIn("SYNTH-PREFIX-RAW", text)
        self.assertNotIn(capture("idle", frames)["sha256"], text)


if __name__ == "__main__":
    unittest.main()
