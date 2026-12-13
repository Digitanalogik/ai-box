"""VM-0a ownership/2 final appraisal: one simulated copy, then an independent negative matrix.

The appraisal believes nothing it is handed. It recomputes the basis from the
attempt, re-runs the authorization from the kept evidence, verifies the ledger
and links the typed copy receipt to all of them and to the final receipt.
"""
import copy
import json
import re
import unittest

from lab.vm0 import fixtures as fx, ownership as own, summary
from lab.vm0.strict import digest
from tests.test_vm0_bound import references
from tests.test_vm0_bound_prefix import allocation, capture, reservation
from tests.test_vm0_ownership import (CANARY, MS, ODD, T0, Common, copy_receipt, drive, fresh,
                                      happy, owner_read, recheck, released, requests, stamp,
                                      trust)


def positive(ready=None):
    """The positive control and everything the controller keeps for review."""
    world, outs = drive(happy(), ready=ready)
    ch = released(outs, "challenge")
    ev = fresh(ch)
    held = {"canary_sha256": CANARY, "challenge": ch, "owner_read": ev["owner_read"],
            "owner_read_stamp": ev["owner_read_stamp"], "recheck": ev["recheck"],
            "recheck_stamp": ev["recheck_stamp"], "authorize_stamp": ev["stamp"],
            "copy_receipt": copy_receipt(released(outs, "request")), "ledger": world["ledger"]}
    return world, outs, held


def appraise(held=None, attempt=None, raw=None, plan=None, receipt=None, t=None):
    a, frames = fx.attempt()
    p, r = references()
    args = (attempt if attempt is not None else a, raw if raw is not None else frames,
            plan if plan is not None else p, receipt if receipt is not None else r,
            held if held is not None else positive()[2], t or trust())
    before = copy.deepcopy(args)
    out = own.appraise(*args)
    assert before == args, "appraise changed its input"
    return out


def ledger_of(world):
    return [e["op"] for e in own.verify(world["ledger"]) or []]


class Appraisal(Common):
    def blocked(self, r, *codes):
        self.check(r)
        self.assertEqual(r["status"], "BLOCKED")
        self.assertEqual(r["ownership"]["status"], "NOT_BOUND")
        self.assertFalse(r["preserved"])                       # never inferred
        self.assertEqual(r["next_actions"], [{"verb": "PRESERVE"}])
        self.assertNotEqual(r["pair"], "MATCHED")
        self.assertIn(r["decision_hint"], ("FIX_SETUP", "FIX_COLLECTION"))
        s = summary.summarize(r)
        self.assertEqual((s["status"], s["preserved"], s["next_actions"]), ("BLOCKED", False, ["PRESERVE"]))
        for code in codes:
            self.assertIn(code, r["reasons"])


class PositiveControl(Appraisal):
    def test_one_simulated_copy_then_preservation(self):
        world, outs, held = positive()
        self.assertEqual(requests(outs), 1)
        self.assertEqual([o["phase"] for o in outs],
                         ["READY", "CHALLENGED", "AUTHORIZED", "REQUESTED", "COPIED"])
        self.assertEqual(outs[-1]["next_actions"], [{"verb": "PRESERVE"}])
        self.assertEqual(ledger_of(world), ["ISSUE", "CONSUME", "RECEIPT"])
        r = appraise(held)
        self.check(r)
        self.assertEqual((r["status"], r["pair"], r["collection"]), ("COMPLETE_PENDING_REVIEW", "MATCHED", "OK"))
        self.assertEqual(r["ownership"], {"status": "CONSUMED_ONCE", "checks": dict.fromkeys(own.CHECKS, True)})
        self.assertTrue(r["preserved"])                        # from the recorded preservation only
        self.assertEqual((r["next_actions"], r["reasons"]), ([], []))
        s = own.summarize(r)
        self.assertEqual((s["status"], s["ownership"], s["requests"]), ("COMPLETE_PENDING_REVIEW", "CONSUMED_ONCE", 0))
        self.assertEqual(summary.summarize(r)["decision_hint"], "SIMULATION_ONLY")

    def test_a_completed_copy_survives_a_restart_unchanged(self):
        world, outs, held = positive()
        world, out = own.step(world, {"kind": "restart", "fault": "none"}, trust(instance="ctl-b"))
        self.assertEqual(out["phase"], "COPIED")
        self.assertEqual(appraise(dict(held, ledger=world["ledger"]))["status"], "COMPLETE_PENDING_REVIEW")

    def test_nothing_handed_in_is_believed(self):
        world, outs, held = positive()
        auth = drive(happy()[:2])[0]["controller"]["authorization"]
        self.blocked(appraise(dict(held, authorization=auth)), "lifecycle.missing_evidence")
        self.blocked(appraise({k: v for k, v in held.items() if k != "ledger"}), "lifecycle.missing_evidence")


class NegativeMatrix(Appraisal):
    def setUp(self):
        self.world, self.outs, self.held = positive()

    def edited(self, **edit):
        return dict(copy.deepcopy(self.held), **edit)

    def test_truncation(self):
        h, cr = self.held, self.held["copy_receipt"]
        for key in own.HELD:
            with self.subTest(missing=key):
                self.blocked(appraise({k: v for k, v in h.items() if k != key}), "lifecycle.missing_evidence")
        for key in ("guest_manifest", "host_copy", "consumption_sha256", "authorization_sha256"):
            with self.subTest(receipt_without=key):
                self.blocked(appraise(self.edited(copy_receipt={k: v for k, v in cr.items() if k != key})),
                             "bound.receipt_mismatch")
        partial = dict(cr, host_copy={"bytes": 2048, "sha256": cr["host_copy"]["sha256"]})
        self.blocked(appraise(self.edited(copy_receipt=partial)), "lifecycle.collection_mismatch")
        journal = h["ledger"]["journal"]
        for store in ({"journal": journal[:2], "anchor": own.anchor_for(journal[:2])},   # certain, no RECEIPT
                      {"journal": journal[:2], "anchor": h["ledger"]["anchor"]},         # uncertain
                      own.empty_ledger()):
            self.blocked(appraise(self.edited(ledger=store)), "lifecycle.missing_evidence",
                         "bound.collection_unauthorized")
        a, raw = fx.attempt()
        self.blocked(appraise(attempt=fx.attempt(preserve=False)[0]))       # no preservation yet
        obs = a["observations"]
        self.blocked(appraise(attempt=fx.attempt(observations=obs[:8])[0]))  # no collection
        short = dict(raw)
        key = sorted(short)[0]
        short[key] = short[key][:-1]
        self.blocked(appraise(raw=short), "pair.raw_window_mismatch")
        plan, receipt = references()
        receipt["windows"].pop("erofs")
        self.blocked(appraise(receipt=receipt), "bound.receipt_mismatch")
        self.blocked(appraise(self.edited(owner_read_stamp={"boot_id": stamp(1)["boot_id"]})), "lifecycle.out_of_order")

    def test_duplicate_use(self):
        h = self.held
        journal = copy.deepcopy(h["ledger"]["journal"])
        second = dict(journal[1], t_ns=journal[1]["t_ns"] + 1)
        for store in (self.rechain(journal[:2] + [second] + journal[2:]),       # a second CONSUME
                      self.rechain(journal + [dict(journal[2])]),               # a second RECEIPT
                      self.rechain(journal + [dict(journal[0], challenge_id="ch-0002")])):   # a second ISSUE
            self.assertIsNone(own.verify(store))
            self.blocked(appraise(self.edited(ledger=store)), "bound.collection_unauthorized")
        a, raw = fx.attempt()
        obs = a["observations"]
        twice = obs[:9] + [dict(obs[8], seq=10)]
        self.blocked(appraise(attempt=fx.attempt(observations=twice)[0]))       # a second copy observed
        replay = dict(h["challenge"], issued_ns=T0 - MS, deadline_ns=T0 - MS + own.DEADLINE_NS)
        self.blocked(appraise(self.edited(challenge=replay, owner_read=owner_read(replay),
                                          recheck=recheck(replay))))
        other_run = copy_receipt(dict(released(self.outs, "request"), consumption_sha256=digest({"other": 1})))
        self.blocked(appraise(self.edited(copy_receipt=other_run)), "bound.receipt_mismatch")

    def rechain(self, entries):
        journal = []
        for e in entries:
            e = dict(e, index=len(journal), prev_sha256=digest(journal[-1]) if journal else own.GENESIS)
            journal.append(e)
        return {"journal": journal, "anchor": own.anchor_for(journal)}

    def test_crash_boundaries(self):
        def run(events, *more):
            world, outs = drive(happy()[:events] + list(more))
            return world
        cases = {"after issue": run(1), "after authorization": run(2), "after consume": run(3),
                 "lost response": run(3, {"kind": "lost", "stamp": stamp(9)}),
                 "interrupted copy": run(3, {"kind": "interrupt"}),
                 "copy then anomaly": run(4, {"kind": "consume", "stamp": stamp(9)})}
        world = run(4)
        lost, _ = own.step(world, {"kind": "restart", "fault": "lost_write"}, trust(instance="ctl-b"))
        cases["receipt write lost"] = lost
        for fault in ("journal_ahead", "torn", "journal_behind"):
            cases[fault], _ = own.step(world, {"kind": "restart", "fault": fault}, trust(instance="ctl-b"))
        for name, w in cases.items():
            with self.subTest(case=name):
                self.blocked(appraise(self.edited(ledger=w["ledger"])), "bound.collection_unauthorized")

    def test_cross_attempt_swaps(self):
        h = self.held
        plan, receipt = references(attempt_id="a0002")
        self.blocked(appraise(plan=plan, receipt=receipt))
        plan, receipt = references()
        w = receipt["windows"]
        w["idle"], w["erofs"] = w["erofs"], w["idle"]
        self.blocked(appraise(receipt=receipt))
        a, raw = fx.attempt()
        keys = sorted(raw)
        self.blocked(appraise(raw={keys[0]: raw[keys[1]], keys[1]: raw[keys[0]]}))
        foreign = dict(h["challenge"], attempt_id="a0002")
        self.blocked(appraise(self.edited(challenge=foreign, owner_read=owner_read(foreign),
                                          recheck=recheck(foreign))), "lifecycle.contradictory")
        for edit in ({"attempt_id": "a0002"}, {"vm_id": fx.OTHER_ID}, {"plan_sha256": digest(references("a" * 64)[0])}):
            with self.subTest(receipt=sorted(edit)):
                self.blocked(appraise(self.edited(copy_receipt=dict(h["copy_receipt"], **edit))),
                             "lifecycle.contradictory")
        renamed = [dict(e, attempt_id="a0002") for e in h["ledger"]["journal"]]
        self.blocked(appraise(self.edited(ledger=self.rechain(renamed))), "lifecycle.missing_evidence")
        obs, frames = fx.stages()
        first, second = copy.deepcopy(obs[6]), copy.deepcopy(obs[7])
        first["seq"], second["seq"] = 8, 7
        reordered, _ = fx.attempt(observations=obs[:6] + [second, first], preserve=False)
        caps = {"idle": capture("idle"), "erofs": capture("erofs")}
        ready = own.prepare(reordered, frames, reservation(), allocation(), caps, CANARY)
        self.assertEqual(ready["status"], "READY")
        _, _, other = positive(ready=ready)            # authorized for erofs first, appraised idle first
        self.blocked(appraise(other), "lifecycle.contradictory")
        self.blocked(appraise(self.edited(canary_sha256=fx.sha("another-canary"))), "lifecycle.contradictory")
        self.blocked(appraise(t=trust(observer="obs-0002")), "lifecycle.untrusted_source")

    def test_copy_and_final_receipts_must_agree(self):
        changed = {"files": 7, "bytes": 4096, "sha256": fx.sha("bundle")}
        world, outs = drive(happy()[:3] + [lambda w, o: {"kind": "response", "stamp": stamp(5),
                                                         "copy_receipt": copy_receipt(released(o, "request"),
                                                                                      guest_manifest=changed)}])
        self.assertEqual(outs[-1]["phase"], "COPIED")             # consistent in itself at T4 ...
        cr = copy_receipt(released(outs, "request"), guest_manifest=changed)
        self.blocked(appraise(self.edited(copy_receipt=cr, ledger=world["ledger"])),
                     "lifecycle.collection_mismatch")             # ... but not with T5 evidence
        # The honest receipt is valid at T5 but is not the one this ledger accepted.
        self.blocked(appraise(self.edited(ledger=world["ledger"])), "bound.receipt_mismatch")

    def test_payload_booleans_are_not_oracles(self):
        h = self.held
        for edit in ({"copy_receipt": dict(h["copy_receipt"], verified=True)},
                     {"owner_read": dict(h["owner_read"], fresh=True)},
                     {"recheck": dict(h["recheck"], authenticated=True)},
                     {"challenge": dict(h["challenge"], single_use=True)},
                     {"copy_receipt": dict(h["copy_receipt"], transport_rc=False)}):
            with self.subTest(edit=sorted(edit)):
                self.blocked(appraise(self.edited(**edit)))
        journal = [dict(e, persisted=True) for e in h["ledger"]["journal"]]
        self.blocked(appraise(self.edited(ledger=self.rechain(journal))), "lifecycle.missing_evidence")

    def test_odd_values_never_complete(self):
        def leaves(node, path=()):
            if type(node) is dict:
                for k, v in node.items():
                    yield path + (k,)
                    yield from leaves(v, path + (k,))
            elif type(node) is list:
                for i, v in enumerate(node):
                    yield path + (i,)
                    yield from leaves(v, path + (i,))
        a, raw = fx.attempt()
        plan, receipt = references()
        tried = 0
        for path in list(leaves(self.held)):
            for value in ODD[::2]:
                h = copy.deepcopy(self.held)
                node = h
                for key in path[:-1]:
                    node = node[key]
                if own.same(node[path[-1]], value):
                    continue
                node[path[-1]] = value
                r = own.appraise(a, raw, plan, receipt, h, trust())
                tried += 1
                self.assertEqual(r["status"], "BLOCKED", path)
                self.assertFalse(r["preserved"])
        self.assertGreater(tried, 600)

    def test_summaries_carry_no_identifier_digest_or_path(self):
        for r in (appraise(), appraise(self.edited(canary_sha256=None))):
            for s in (summary.summarize(r), own.summarize(r)):
                text = json.dumps(s)
                for secret in (fx.VM_ID, fx.NONCE, fx.HOST_KEY, "ch-0001", "obs-0001", "ctl-a", "/run/", "/ro/"):
                    self.assertNotIn(secret, text)
                self.assertIsNone(re.search(r"[0-9a-f]{64}", text))


if __name__ == "__main__":
    unittest.main()
