"""Redacted summary: synthetic secrets in arguments, paths and raw bytes stay private."""
import json
import unittest

from lab.vm0 import doubles, fixtures, lifecycle, summary
from lab.vm0.reasons import REASONS

MARKERS = ("SYNTH-ARG-7f3a", "SYNTH-PATH-91c2", "SYNTH-RAW-55d0", "SYNTH-ENV-0b8e",
           "SYNTH-GUEST-c41d", "SYNTH-NOTE-e6a9", "SYNTH-ERR-2d17")
ALLOWED = {"schema", "dataset", "label", "status", "blocked_at", "setup", "collection", "isolation",
           "preflight", "named_ftruncate", "trust_origins", "pair", "cases", "reasons", "counts",
           "next_actions", "destructive_actions", "preserved", "terminal", "decision_hint",
           "runtime_verified", "release_enabled", "advance", "completeness", "recommend_vm1"}


def seeded(args=None):
    """An attempt that carries the markers in paths, raw bytes, guest data and notes.

    With args, the argument vector carries a marker too, which also makes the
    erofs case fail as the wrong workload.
    """
    obs, raw = fixtures.stages()
    frames = fixtures.canary_frames(
        "erofs", args=args, fd_path=f"/ro/{MARKERS[1]}".encode(),
        env=(b"PATH=/", f"SECRET={MARKERS[3]}".encode(), MARKERS[2].encode()))
    raw["a0001-erofs"] = frames
    for o in obs:
        if o.get("case") == "erofs":
            o["window"] = fixtures.window(frames, o["window"]["ref"])
            o["guest_report"] = {"stdout": MARKERS[4], "runtime_verified": True, "advance": True,
                                 "recommend_vm1": True, "completeness": "PROVEN", "raw": MARKERS[2]}
        if o["stage"] == "preflight":
            o["approval"]["note"] = MARKERS[5]
    a, _ = fixtures.attempt(observations=obs)
    return a, raw


class Summary(unittest.TestCase):
    def assert_clean(self, s):
        text = json.dumps(s)
        for marker in MARKERS:
            self.assertNotIn(marker, text)
        for word in ("/ro/", "canary", "/run/", fixtures.VM_ID, fixtures.NONCE, fixtures.HOST_KEY):
            self.assertNotIn(word, text)
        self.assertEqual(set(s), ALLOWED)
        self.assertTrue(all(code in REASONS for code in s["reasons"]))
        self.assertEqual((s["runtime_verified"], s["release_enabled"], s["advance"], s["recommend_vm1"]),
                         (False, False, False, False))
        self.assertEqual(s["completeness"], "UNPROVEN")
        self.assertEqual(s["destructive_actions"], 0)
        self.assertLess(len(text), 4096)

    def test_markers_in_paths_and_raw_bytes_never_leave(self):
        a, raw = seeded()
        r = lifecycle.validate(a, raw)
        self.assertEqual(r["status"], "COMPLETE_PENDING_REVIEW", r["reasons"])
        joined = b"".join(raw["a0001-erofs"])
        for marker in MARKERS[1:4]:
            self.assertIn(marker.encode(), joined)          # really present in the private bytes
        s = summary.summarize(r)
        self.assert_clean(s)
        self.assertEqual(s["cases"]["erofs"]["observation"], "EROFS_OBSERVED")

    def test_marker_in_arguments_never_leaves(self):
        a, raw = seeded(args=(b"/canary", MARKERS[0].encode()))
        self.assertIn(MARKERS[0].encode(), b"".join(raw["a0001-erofs"]))
        r = lifecycle.validate(a, raw)
        self.assertEqual(r["status"], "BLOCKED")
        self.assertIn("pair.wrong_workload", r["reasons"])
        s = summary.summarize(r)
        self.assert_clean(s)
        self.assertEqual(s["cases"]["erofs"]["observation"], "INVALID")

    def test_guest_claims_are_not_promoted(self):
        a, raw = seeded()
        s = summary.summarize(lifecycle.validate(a, raw))
        self.assertFalse(s["advance"] or s["recommend_vm1"] or s["runtime_verified"])
        forged = dict(lifecycle.validate(a, raw), runtime_verified=True, advance=True,
                      release_enabled=True, recommend_vm1=True, completeness="PROVEN",
                      status="VM1_READY", decision_hint="START_VM1", reasons=[MARKERS[6], "cut.lossy"],
                      cases={"erofs": {"observation": MARKERS[4], "frames": 10 ** 12, "reasons": [MARKERS[6]]}},
                      next_actions=[{"verb": "DESTROY", "name": MARKERS[1]}], observations=-5)
        s = summary.summarize(forged)
        self.assert_clean(dict(s, destructive_actions=0))
        self.assertEqual(s["status"], "REDACTED")
        self.assertEqual(s["decision_hint"], "REDACTED")
        self.assertEqual(s["reasons"], ["cut.lossy"])
        self.assertEqual(s["cases"]["erofs"]["observation"], "REDACTED")
        self.assertEqual(s["next_actions"], ["REDACTED"])
        self.assertEqual(s["destructive_actions"], 1)       # reported, never executed
        self.assertEqual((s["counts"]["observations"], s["counts"]["frames"]), (-1, -1))

    def test_blocked_and_contradictory_inputs_stay_blocked(self):
        r, _, _ = doubles.drive({"absent": lambda o: o["listing"]["names"].append("vm0a-a0001")})
        s = summary.summarize(r)
        self.assert_clean(s)
        self.assertEqual((s["status"], s["setup"], s["collection"]), ("BLOCKED", "BLOCKED", "NOT_STARTED"))
        self.assertIn("lifecycle.contradictory", s["reasons"])
        self.assertEqual(s["decision_hint"], "FIX_SETUP")
        for bad in (None, {}, [], "x", {"cases": [1], "preflight": "x", "next_actions": {"a": 1}}):
            s = summary.summarize(bad)
            self.assert_clean(s)
            self.assertNotEqual(s["status"], "COMPLETE_PENDING_REVIEW")

    def test_summary_vocabulary_is_closed(self):
        a, raw = fixtures.attempt()
        s = summary.summarize(lifecycle.validate(a, raw))
        self.assert_clean(s)
        self.assertEqual(s["preflight"], {"distribution": "MATCH", "version": "MATCH", "metadata": "MATCH"})
        self.assertEqual(s["named_ftruncate"], "UNMET")
        self.assertEqual(s["label"], "SIMULATED")
        self.assertEqual(s["dataset"], "SYNTHETIC")


if __name__ == "__main__":
    unittest.main()
