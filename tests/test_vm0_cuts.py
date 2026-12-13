"""Cut and series checks. Synthetic records; completeness always stays UNPROVEN."""
import unittest

from lab.vm0 import fixtures
from lab.vm0.cuts import check_cut, check_series

EXPECT = {"runtime_id": fixtures.CASES["idle"]["cid"], "session": "Default", "conn": 1, "epoch": 1}


def cut(total=9, t0=100):
    return fixtures.cut(total, 1, t0)


def sink(c):
    return c["actions"][2]["trace"]["sessions"][0]["sinks"][0]


def conn(c, i):
    return c["actions"][i]["result"]["conns"][0]


class Cut(unittest.TestCase):
    def status(self, edit, status, reason, previous=0):
        c = cut()
        edit(c)
        r = check_cut(c, EXPECT, previous)
        self.assertEqual(r["status"], status, r["reasons"])
        self.assertIn(reason, r["reasons"])
        self.assertEqual(r["completeness"], "UNPROVEN")

    def test_clean_cut_is_local_only(self):
        r = check_cut(cut(), EXPECT)
        self.assertEqual(r, {"status": "CLEAN_LOCAL", "reasons": [], "frames_total": 9,
                             "completeness": "UNPROVEN"})

    def test_drops_are_never_clean(self):
        def equal(c):
            sink(c)["dropped"] = 7
            for i in (1, 3):
                conn(c, i)["last_dropped"] = conn(c, i)["max_dropped"] = 7
        self.status(equal, "LOSSY", "cut.lossy")                     # positive and equal on both sides
        self.status(lambda c: sink(c).update(dropped=1), "LOSSY", "cut.lossy")   # last drop, no header
        self.status(lambda c: conn(c, 3).update(last_dropped=1), "LOSSY", "cut.lossy")
        self.status(lambda c: conn(c, 1).update(first_dropped=2), "LOSSY", "cut.lossy")

    def test_failed_or_missing_actions(self):
        self.status(lambda c: c["actions"][3].update(result={"ok": False, "read": 0, "eof": False,
                    "frames_total": 9, "conns": []}), "INVALID", "cut.drain_failed")
        self.status(lambda c: c["actions"][0].update(rc=1), "INVALID", "cut.action_failed")
        self.status(lambda c: c["actions"][4].update(rc=None), "INVALID", "cut.missing_evidence")
        self.status(lambda c: c["actions"][2].update(trace={"parsed": False}), "INVALID",
                    "cut.missing_evidence")
        self.status(lambda c: c["actions"].pop(4), "INVALID", "cut.order")
        self.status(lambda c: c["actions"].insert(0, dict(c["actions"][0])), "INVALID", "cut.order")
        self.status(lambda c: c["actions"].reverse(), "INVALID", "cut.order")
        self.status(lambda c: c["actions"][3].update(t_ns=105), "INVALID", "cut.order")
        self.status(lambda c: c["actions"][1].update(note="x"), "INVALID", "cut.missing_evidence")
        self.status(lambda c: c.update(source="guest"), "INVALID", "cut.missing_evidence")

    def test_same_session_and_connection(self):
        for i in (0, 2, 4):
            self.status(lambda c, i=i: c["actions"][i].update(id="d" * 64), "INVALID", "cut.session_changed")
        self.status(lambda c: c["actions"][0].pop("id"), "INVALID", "cut.missing_evidence")
        self.status(lambda c: c["actions"][2]["trace"]["sessions"][0].update(name="Other"), "INVALID",
                    "cut.session_changed")
        self.status(lambda c: c["actions"][2]["trace"]["sessions"].append(
            c["actions"][2]["trace"]["sessions"][0]), "INVALID", "cut.session_changed")
        self.status(lambda c: conn(c, 3).update(epoch=2), "INVALID", "cut.connection_changed")
        self.status(lambda c: conn(c, 1).update(conn=2), "INVALID", "cut.connection_changed")
        self.status(lambda c: c["actions"][3]["result"]["conns"].append(dict(conn(c, 3), conn=2)),
                    "INVALID", "cut.extra_connection")
        self.status(lambda c: c["receiver"].update(connections_seen=2), "INVALID", "cut.extra_connection")
        self.status(lambda c: c["actions"][1]["result"].update(eof=True), "INVALID", "cut.connection_closed")
        self.status(lambda c: conn(c, 3).update(closed=True), "INVALID", "cut.connection_closed")

    def test_counters_history_and_async_frames(self):
        self.status(lambda c: conn(c, 3).update(dropped_decreases=1), "INVALID", "cut.counter_decrease")
        self.status(lambda c: (c["actions"][3]["result"].update(frames_total=8),
                               conn(c, 3).update(frames=8)), "INVALID", "cut.counter_decrease")
        self.status(lambda c: conn(c, 1).update(invalid=1), "INVALID", "cut.malformed_frames")
        self.status(lambda c: c["receiver"].update(truncated_total=1), "INVALID", "cut.malformed_frames")
        self.status(lambda c: (c["actions"][3]["result"].update(frames_total=10, read=1),
                               conn(c, 3).update(frames=10)), "ASYNC", "cut.async_between_drains")
        self.status(lambda c: c["receiver"].update(events_after_pause=1), "ASYNC", "cut.async_between_drains")
        self.status(lambda c: None, "INVALID", "cut.counter_decrease", previous=12)

    def test_zero_or_no_new_frames(self):
        r = check_cut(fixtures.cut(0, 1), EXPECT)
        self.assertEqual(r["status"], "EMPTY")
        self.status(lambda c: None, "EMPTY", "cut.empty", previous=9)

    def test_malformed_cut(self):
        for c in (None, {}, {"source": "controller", "actions": "x", "receiver": {}},
                  {"source": "controller", "actions": [None] * 5, "receiver": {}}):
            self.assertEqual(check_cut(c, EXPECT)["status"], "INVALID")


class Series(unittest.TestCase):
    def series(self, make, n=100):
        return check_series([make(i) for i in range(n)], EXPECT, 100)

    def test_clean_series_is_still_unproven(self):
        r = self.series(lambda i: fixtures.cut(10 * (i + 1), 1, 100 + 100 * i))
        self.assertEqual(r["status"], "CONSISTENT_LOCAL")
        self.assertEqual(r["counts"], {"CLEAN_LOCAL": 100})
        self.assertEqual(r["completeness"], "UNPROVEN")

    def test_hundred_empty_or_lossy_cuts_fail(self):
        empty = self.series(lambda i: fixtures.cut(0, 1, 100 + 100 * i))
        self.assertEqual((empty["status"], empty["counts"]), ("FAILED", {"EMPTY": 100}))
        flat = self.series(lambda i: fixtures.cut(10, 1, 100 + 100 * i))   # no new frames after the first
        self.assertEqual(flat["status"], "FAILED")
        self.assertEqual(flat["counts"]["EMPTY"], 99)

        def lossy(i):
            c = fixtures.cut(10 * (i + 1), 1, 100 + 100 * i)
            sink(c)["dropped"] = 4
            return c
        r = self.series(lossy)
        self.assertEqual((r["status"], r["counts"]), ("FAILED", {"LOSSY": 100}))

    def test_count_and_identity(self):
        r = self.series(lambda i: fixtures.cut(10 * (i + 1), 1, 100 + 100 * i), n=99)
        self.assertIn("series.count", r["reasons"])

        def switch(i):
            c = fixtures.cut(10 * (i + 1), 1 if i < 50 else 2, 100 + 100 * i)
            return c
        r = self.series(switch)
        self.assertIn("series.identity_changed", r["reasons"])
        for bad in (None, "x", [None]):
            self.assertEqual(check_series(bad, EXPECT, 100)["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
