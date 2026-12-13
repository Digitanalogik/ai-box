"""Offline regression tests added during W02 review. No launcher or guest."""
import unittest
from unittest.mock import patch

from lab.vm0 import cuts, distribution, doubles, evidence, fixtures as fx, lifecycle, startup, summary
from lab.vm0.strict import digest
from tools.runsc_preflight import MAX_OUTPUT

CONTEXT = ("time|thread_id|task_start_time|group_id|thread_group_start_time|container_id|"
           "credentials|cwd|process_name|parent_thread_group_id|is_exec_session")


def metadata():
    """944 raw points plus the 7 named points required by the fixture, not runtime output."""
    names = [s + "\n" for s in fx.metadata_text().splitlines()
             if ", optional fields:" in s and "syscall/sysno/" not in s]
    raw = [f"Name: syscall/sysno/{n}/{phase}, optional fields: [], context fields: [{CONTEXT}]\n"
           for n in range(472) for phase in ("enter", "exit")]
    lines = sorted(raw + names)
    return f"POINTS ({len(lines)})\n" + "".join(lines) + "\nSINKS (1)\nName: remote\n"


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


class Metadata(unittest.TestCase):
    def test_large_valid_projection(self):
        text = metadata()
        self.assertTrue(65536 < len(text.encode()) < MAX_OUTPUT)
        self.assertEqual(evidence.compare_metadata(text, "amd64"), {})
        obs = fx.stages()[0][:6]
        obs[5]["metadata_text"] = text
        r = evaluate(obs)
        self.assertEqual(r["preflight"]["metadata"], "MATCH")
        self.assertEqual(r["preflight"]["named_ftruncate"], "UNMET")
        self.assertFalse(r["runtime_verified"])

    def test_invalid_multibyte_oversize_is_blocked_before_parser(self):
        obs = fx.stages()[0][:6]
        obs[5]["metadata_text"] = "ä" * (MAX_OUTPUT // 2 + 1)
        with patch.object(lifecycle, "compare_metadata", side_effect=AssertionError("oversize parsed")):
            r = evaluate(obs)
        self.assertEqual(r["preflight"]["metadata"], "MISMATCH")
        self.assertEqual(verbs(r), ["PRESERVE"])

    def test_large_missing_point_or_invalid_encoding_is_blocked(self):
        for text in (metadata().replace("syscall/openat/exit,", "extra/other/exit,"), "\ud800"):
            obs = fx.stages()[0][:6]
            obs[5]["metadata_text"] = text
            r = evaluate(obs)
            self.assertEqual(r["preflight"]["metadata"], "MISMATCH")
            self.assertEqual(verbs(r), ["PRESERVE"])


class Consistency(unittest.TestCase):
    def test_no_session_requires_real_parse_and_coherent_state(self):
        control = {"control": "unknown_point", "create": {"rc": 0, "cause": "created"},
                   "trace_list": {"parsed": True, "sessions": []}, "start_issued": False,
                   "state_after": {"exists": True, "status": "created"},
                   "frames_total": 0, "warnings": ["synthetic warning"]}
        self.assertEqual(startup.check_negative_control(control)["status"], "HELD")
        for edit in ({"trace_list": {"parsed": False, "sessions": []}},
                     {"trace_list": {"sessions": []}},
                     {"state_after": {"exists": False, "status": "running"}},
                     {"create": {"rc": 0, "cause": "unrelated"}}):
            with self.subTest(field=next(iter(edit))):
                result = startup.check_negative_control(dict(control, **edit))
                self.assertNotEqual(result["status"], "HELD")
                if "trace_list" in edit:
                    self.assertEqual(result["status"], "INCONCLUSIVE")

    def test_flags_are_a_closed_profile(self):
        for change in ("missing", "duplicate", "extra"):
            with self.subTest(change=change):
                obs = fx.stages()[0][:7]
                flags = obs[6]["startup"]["invocation"]["flags"]
                if change == "missing":
                    flags.remove("--pod-init-config")
                else:
                    flags.append(flags[0] if change == "duplicate" else "--unknown-fixture")
                self.assertIn("pair.startup_blocked", evaluate(obs)["reasons"])

    def test_approval_shape_link_count_and_executability(self):
        for bad in ("link-bool", "link-float", "ref", "mode"):
            with self.subTest(bad=bad):
                a, m = fx.approval(), fx.manifest()
                if bad == "ref":
                    a["approval_id"] = None
                elif bad == "mode":
                    m["members"][0]["mode"] = a["members"][0]["mode"] = "0644"
                else:
                    m["members"][0]["nlink"] = True if bad == "link-bool" else 1.0
                r = distribution.compare(a, m)
                self.assertFalse(r["ok"])
                self.assertFalse(any(distribution.invocation_allowed(r, p) for p in distribution.PURPOSES))

    def test_frame_and_byte_counts_are_integers(self):
        for key in ("bytes", "frames", "host"):
            with self.subTest(key=key):
                obs = fx.stages()[0]
                target, field = ((obs[8]["host_copy"], "bytes") if key == "host"
                                 else (obs[6]["window"], key))
                target[field] = float(target[field])
                self.assertEqual(evaluate(obs)["status"], "BLOCKED")

    def test_both_members_use_the_same_read_only_target(self):
        obs = fx.stages()[0][:8]
        obs[7]["hashes"].update(before=fx.sha("else"), after=fx.sha("else"))
        r = evaluate(obs)
        self.assertEqual((r["status"], r["pair"]), ("BLOCKED", "UNMATCHED"))

    def test_mount_options_must_be_strings(self):
        obs = fx.stages()[0][:7]
        obs[6]["mount"]["options"].append(None)
        self.assertEqual(evaluate(obs)["status"], "BLOCKED")

    def test_inventory_must_pair_unique_names_and_ids(self):
        for bad in ("counts", "ids", "names"):
            with self.subTest(bad=bad):
                obs = fx.stages()[0][:1]
                listing = obs[0]["listing"]
                if bad != "counts":
                    listing["ids"].append(fx.OTHER_ID if bad == "ids" else fx.VM_ID)
                listing["names"].append("vm0a-older" if bad == "names" else "third")
                self.assertEqual(verbs(evaluate(obs)), ["PRESERVE"])

    def test_nonmonotonic_cross_cut_times(self):
        expect = {"runtime_id": fx.CASES["idle"]["cid"], "session": "Default", "conn": 1, "epoch": 1}
        for t in (50, 100, 140):
            series = [fx.cut(9, 1, 100), fx.cut(18, 1, t)]
            self.assertEqual(cuts.check_series(series, expect, 2)["status"], "FAILED")

    def test_summary_accepts_only_reason_lists(self):
        for value in (1, {"text": "synthetic"}):
            result = summary.summarize({"reasons": value, "cases": {"idle": {"reasons": value}}})
            self.assertEqual(result["reasons"], [])
            self.assertEqual(result["cases"]["idle"]["reasons"], [])


if __name__ == "__main__":
    unittest.main()
