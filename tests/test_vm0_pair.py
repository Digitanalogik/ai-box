"""Fixed idle and EROFS cases and their pairing. Hand-encoded synthetic frames."""
import copy
import unittest

from lab.vm0 import fixtures
from lab.vm0.fixtures import CASES, syscall
from lab.vm0.pair import check_case, check_pair
from lab.vm0.wire import HEADER

EXPECT = {"version_text": fixtures.VERSION_TEXT, "sentry_sha256": fixtures.sha("gvisor-bin/gvisor_sentry")}


def build(name, raw=None):
    obs, raw = fixtures.case(name, 7, raw)
    return obs, raw


def with_frames(name, raw):
    """A case whose window, cut and frames agree, so only the pattern decides."""
    obs, raw = build(name, raw)
    return check_case(obs, raw, EXPECT)


class Case(unittest.TestCase):
    def test_denial_and_idle_with_simulation_label(self):
        r = with_frames("erofs", None)
        self.assertEqual((r["observation"], r["valid"], r["label"]), ("EROFS_OBSERVED", True, "SIMULATED"))
        self.assertEqual(r["completeness"], "UNPROVEN")
        i = with_frames("idle", None)
        self.assertEqual((i["observation"], i["valid"]), ("IDLE_PATTERN_ONLY", True))
        self.assertEqual(i["attempt_absent"], "NOT_INFERRED")
        self.assertEqual(with_frames("erofs", fixtures.canary_frames("erofs", denied_result=0))["observation"],
                         "EROFS_OBSERVED")

    def test_missing_final_event_looks_like_idle_but_is_inconclusive(self):
        idle_like = fixtures.canary_frames("idle", CASES["erofs"]["cid"], args=(b"/canary", b"erofs"))
        r = with_frames("erofs", idle_like)
        self.assertEqual(r["observation"], "INCONCLUSIVE")
        self.assertIn("pair.unexpected_pattern", r["reasons"])
        denied = fixtures.canary_frames("erofs", CASES["idle"]["cid"], args=(b"/canary", b"idle"))
        self.assertEqual(with_frames("idle", denied)["observation"], "INCONCLUSIVE")

    def test_wrong_container_thread_and_identity(self):
        cid = CASES["erofs"]["cid"]
        frames = fixtures.canary_frames("erofs")
        frames[6] = syscall(7, "f" * 64, 257, -100, "exit", -1, 30, flags=1, time_ns=2050)
        r = with_frames("erofs", frames)
        self.assertEqual(r["observation"], "INVALID")
        self.assertIn("pair.wrong_container", r["reasons"])
        frames = fixtures.canary_frames("erofs")
        frames[6] = syscall(7, cid, 257, -100, "exit", -1, 30, flags=1, thread=2, time_ns=2050)
        self.assertIn("pair.wrong_thread", with_frames("erofs", frames)["reasons"])
        frames = fixtures.canary_frames("erofs")
        frames[6] = HEADER.pack(8, 7, 0) + fixtures.field(2, fixtures.field(2, 30)) + fixtures.field(3, 257)
        self.assertIn("pair.missing_source_identity", with_frames("erofs", frames)["reasons"])
        obs, raw = build("erofs")
        obs["runtime_id"] = None
        self.assertIn("pair.missing_source_identity", check_case(obs, raw, EXPECT)["reasons"])
        obs, raw = build("erofs")
        obs["runtime_id"] = "d" * 64                    # frames carry the guest's ID, not the controller's
        r = check_case(obs, raw, EXPECT)
        self.assertIn("pair.wrong_container", r["reasons"])
        self.assertIn("pair.startup_blocked", r["reasons"])

    def test_workload_must_be_the_planned_canary(self):
        for args in ((b"/canary", b"idle"), (b"/canary",), (b"/bin/sh", b"erofs"),
                     (b"/canary", b"erofs", b"extra")):
            r = with_frames("erofs", fixtures.canary_frames("erofs", args=args))
            self.assertEqual(r["observation"], "INVALID", args)
            self.assertIn("pair.wrong_workload", r["reasons"])

    def test_unpaired_enter_invalid_row_marker_and_return(self):
        cid = CASES["erofs"]["cid"]
        frames = fixtures.canary_frames("erofs")
        del frames[6]                                   # enter without exit
        self.assertIn("pair.unpaired_enter", with_frames("erofs", frames)["reasons"])
        frames = fixtures.canary_frames("erofs")
        frames.insert(3, b"\x08\x00\x07\x00\x00")       # truncated row
        r = with_frames("erofs", frames)
        self.assertEqual(r["observation"], "INVALID")
        self.assertIn("pair.invalid_frame", r["reasons"])
        frames = fixtures.canary_frames("erofs")
        del frames[7:11]                                # no closing marker
        frames += [syscall(7, cid, 257, -100, p, 3, flags=0, time_ns=2900 + i) for i, p in
                   enumerate(("enter", "exit"))]
        self.assertIn("pair.missing_marker", with_frames("erofs", frames)["reasons"])
        for result, reason in ((5, "pair.inconsistent_return"), (3, "pair.inconsistent_return")):
            frames = fixtures.canary_frames("erofs")
            frames[6] = syscall(7, cid, 257, -100, "exit", result, 30, flags=1, time_ns=2050)
            r = with_frames("erofs", frames)
            self.assertEqual(r["observation"], "INCONCLUSIVE")
            self.assertIn(reason, r["reasons"])
        frames = fixtures.canary_frames("erofs")
        frames[6] = syscall(7, cid, 257, -100, "exit", -1, 13, flags=1, time_ns=2050)   # EACCES
        self.assertIn("pair.unexpected_pattern", with_frames("erofs", frames)["reasons"])
        frames = fixtures.canary_frames("erofs")
        frames[5] = syscall(7, cid, 257, -100, "enter", flags=0, time_ns=2045)
        self.assertEqual(with_frames("erofs", frames)["observation"], "INCONCLUSIVE")

    def test_mount_hashes_and_window(self):
        cases = [
            (lambda o, r: o["mount"].update(options=["rw"]), "pair.mount_not_readonly", "INVALID"),
            (lambda o, r: o["mount"].update(options=["ro", "rw"]), "pair.mount_not_readonly", "INVALID"),
            (lambda o, r: o["mount"].update(observed="oci_spec"), "pair.mount_unverified", "INVALID"),
            (lambda o, r: o["mount"].update(source="guest"), "pair.mount_unverified", "INVALID"),
            (lambda o, r: o["mount"].update(mountpoint="/rw"), "pair.mount_unverified", "INVALID"),
            (lambda o, r: o["hashes"].update(after=fixtures.sha("changed")), "pair.hash_changed", "INVALID"),
            (lambda o, r: o["hashes"].pop("after"), "pair.hash_missing", "INCONCLUSIVE"),
            (lambda o, r: o["hashes"].update(source="workload"), "pair.hash_missing", "INCONCLUSIVE"),
            (lambda o, r: o["window"].update(sha256=fixtures.sha("other")), "pair.raw_window_mismatch", "INVALID"),
            (lambda o, r: r.append(r[-1]), "pair.raw_window_mismatch", "INVALID"),
            (lambda o, r: o["window"].update(bytes=1), "pair.raw_window_mismatch", "INVALID"),
            (lambda o, r: o.update(cut=fixtures.cut(12, 2)), "pair.cut_window_mismatch", "INCONCLUSIVE"),
            (lambda o, r: o["cut"]["actions"][2]["trace"]["sessions"][0]["sinks"][0].update(dropped=1),
             "pair.cut_not_clean", "INCONCLUSIVE"),
            (lambda o, r: o["startup"].update(workload_started=True), "pair.startup_blocked", "INCONCLUSIVE"),
            (lambda o, r: o.update(case="truncate"), "pair.case_unknown", "INVALID"),
            (lambda o, r: o.update(case=["erofs"]), "pair.case_unknown", "INVALID"),
            (lambda o, r: o.update(source="guest"), "pair.missing_evidence", "INVALID"),
        ]
        for edit, reason, observation in cases:
            with self.subTest(reason=reason):
                obs, raw = build("erofs")
                edit(obs, raw)
                r = check_case(obs, raw, EXPECT)
                self.assertFalse(r["valid"])
                self.assertIn(reason, r["reasons"])
                self.assertEqual(r["observation"], observation)
        obs, raw = build("erofs")
        self.assertIn("pair.raw_window_mismatch", check_case(obs, None, EXPECT)["reasons"])
        self.assertIn("pair.raw_window_mismatch", check_case(obs, [b"x"] * 65, EXPECT)["reasons"])

    def test_guest_report_is_never_read(self):
        obs, raw = build("erofs")
        obs["guest_report"] = {"observation": "EROFS_OBSERVED", "runtime_verified": True,
                               "exit_status": 0, "advance": True}
        r = check_case(obs, raw, EXPECT)
        self.assertTrue(r["valid"])
        obs, raw = build("idle")
        obs["guest_report"] = {"observation": "EROFS_OBSERVED"}
        self.assertEqual(check_case(obs, raw, EXPECT)["observation"], "IDLE_PATTERN_ONLY")


class Pair(unittest.TestCase):
    def pair(self, edit=None):
        cases = [build("idle")[0], build("erofs")[0]]
        if edit:
            edit(cases)
        raws = [fixtures.canary_frames("idle"), fixtures.canary_frames("erofs")]
        results = [check_case(o, r, EXPECT) for o, r in zip(cases, raws)]
        return check_pair(cases, results)

    def test_matched_pair(self):
        self.assertEqual(self.pair(), {"status": "MATCHED", "reasons": []})

    def test_distinct_identities_are_required(self):
        for key in ("case_attempt_id", "source_epoch", "endpoint"):
            r = self.pair(lambda c, k=key: c[1].update({k: c[0][k]}))
            self.assertEqual(r["status"], "UNMATCHED")
            self.assertIn("pair.duplicate_id", r["reasons"])
        r = self.pair(lambda c: c[1]["window"].update(ref=c[0]["window"]["ref"]))
        self.assertIn("pair.duplicate_id", r["reasons"])

    def test_two_of_a_kind_or_invalid_case_do_not_match(self):
        idle = build("idle")
        r = check_pair([idle[0], copy.deepcopy(idle[0])],
                       [check_case(idle[0], idle[1], EXPECT)] * 2)
        self.assertEqual(r["status"], "UNMATCHED")
        r = self.pair(lambda c: c[1]["hashes"].update(after=fixtures.sha("changed")))
        self.assertIn("pair.not_matched", r["reasons"])
        self.assertEqual(check_pair([], [])["status"], "UNMATCHED")


if __name__ == "__main__":
    unittest.main()
