"""W02 independent checks. Only synthetic state and in-memory compare-and-swap."""
import copy
import unittest

from lab.vm0 import fixtures as fx, ownership as own
from lab.vm0.strict import digest
from tests.test_vm0_ownership import (OTHER_BOOT, copy_receipt, fresh, happy, prepared,
                                     requests, stamp, trust)
from tests.test_vm0_ownership_appraisal import appraise, positive
from tests.test_vm0_ownership_ledger import at, restart


class LedgerReview(unittest.TestCase):
    def blocked(self, out):
        self.assertEqual(out["status"], "BLOCKED")
        self.assertEqual(out["next_actions"], [{"verb": "PRESERVE"}])
        self.assertFalse(out["live_collection_authorized"] or out["actual_collection"])
        self.assertFalse(out["release_enabled"] or out["advance"] or out["runtime_verified"])
        self.assertEqual(out["completeness"], "UNPROVEN")

    def rejected(self, store, proposal):
        prior = copy.deepcopy(store)
        current, reply = own.commit(store, proposal)
        self.assertIsNone(reply)
        self.assertEqual(current, prior)
        self.assertEqual(store, prior)

    def test_outstanding_proposal_after_committed_request_and_crash(self):
        # A writer prepared two genuinely valid proposals, but only one committed.
        # The second one is presented against the CURRENT state after recovery.
        world, outs = at(2)
        pending, _ = own.consume(world["ledger"], world["controller"]["authorization"],
                                 trust(), stamp(5))
        sent, out = own.step(world, happy()[2](world, outs), trust())
        self.assertEqual(requests([out]), 1)
        for fault in own.FAULTS:
            with self.subTest(fault=fault):
                recovered, result = own.step(sent, restart(fault), trust("ctl-b"))
                self.blocked(result)
                self.rejected(recovered["ledger"], pending)

    def test_restart_fences_uncommitted_authorization(self):
        world, _ = at(2)
        p, _ = own.consume(world["ledger"], world["controller"]["authorization"], trust(), stamp(4))
        recovered, out = own.start(world["prepared"], world["ledger"], trust("ctl-b"))
        self.blocked(out)
        self.rejected(recovered["ledger"], p)

    def test_restart_cannot_repeat_an_already_emitted_challenge(self):
        world, outs = at(1)
        self.assertIn("challenge", outs[-1])
        recovered, _ = own.step(world, restart("lost_write"), trust("ctl-b"))
        _, out = own.step(recovered, happy()[0](world, outs), trust("ctl-b"))
        self.assertNotIn("challenge", out)
        self.blocked(out)

    def test_discarded_proposal_has_no_effect_before_commit(self):
        store = own.empty_ledger()
        proposal, f = own.issue(store, prepared(), trust(), stamp(0), "challenge")
        self.assertFalse(f)
        self.assertIsNotNone(proposal)
        self.assertEqual(own.verify(store), [])
        _, out = own.start(prepared(), store, trust("ctl-b"))
        self.assertEqual(out["phase"], "READY")
        self.assertNotIn("challenge", out)

    def test_a_block_cannot_reemit_the_previous_request(self):
        w, _ = at(3)
        store = w["ledger"]
        fields = {"op": "BLOCK", "attempt_id": fx.ATTEMPT, "instance": "ctl-a"}
        p = own._propose(store, own.verify(store), fields, {})
        p["release"] = {"request": w["controller"]["request"]}
        self.rejected(store, p)

    def test_no_request_substitution_at_commit(self):
        w, _ = at(2)
        store = w["ledger"]
        original, _ = own.consume(store, w["controller"]["authorization"], trust(), stamp(4))
        for edit in ({"id": fx.OTHER_ID}, {"verb": "PRESERVE"}, {"extra": True},
                     {"consumption_sha256": "0"*64}, {"authorization_sha256": "0"*64}):
            with self.subTest(field=next(iter(edit))):
                p = copy.deepcopy(original)
                p["release"]["request"].update(edit)
                self.rejected(store, p)

    def test_no_challenge_substitution_at_commit(self):
        ledger = own.empty_ledger()
        p, _ = own.issue(ledger, prepared(), trust(), stamp(0), "challenge")
        p["release"]["challenge"]["channel_epoch"] += 1
        self.rejected(ledger, p)

    def test_receipt_cannot_emit_a_second_request(self):
        w, _ = at(3)
        store, request = w["ledger"], w["controller"]["request"]
        fields = {"op": "RECEIPT", "attempt_id": fx.ATTEMPT, "instance": "ctl-a",
                  "consumption_sha256": request["consumption_sha256"],
                  "copy_receipt_sha256": digest(copy_receipt(request))}
        self.rejected(store, own._propose(store, own.verify(store), fields, {"request": request}))

    def test_identity_change_at_consume(self):
        w, outs = at(2)
        for t in (trust(channel_epoch=8), trust(observer="obs-b"), trust(boot_id=OTHER_BOOT)):
            with self.subTest(field=next(k for k in t if t[k] != trust()[k])):
                self.blocked(own.step(w, happy()[2](w, outs), t)[1])
                p, _ = own.consume(w["ledger"], w["controller"]["authorization"], t, stamp(4))
                self.assertIsNone(p)

    def test_identity_change_at_receipt(self):
        w, outs = at(3)
        for t in (trust(channel_epoch=8), trust(observer="obs-b"), trust(boot_id=OTHER_BOOT)):
            with self.subTest(field=next(k for k in t if t[k] != trust()[k])):
                self.blocked(own.step(w, happy()[3](w, outs), t)[1])

    def test_context_is_bound_before_issue(self):
        w, outs = at(0)
        w["prepared"]["context"]["inet_mac"] = "52:54:00:00:00:03"
        self.blocked(own.step(w, happy()[0](w, outs), trust())[1])

    def test_prepared_state_with_a_contradictory_diagnostic_is_ineligible(self):
        p = dict(prepared(), reasons=["bound.plan_mismatch"])
        self.blocked(own.start(p, own.empty_ledger(), trust())[1])

    def test_second_check_with_extra_network_family(self):
        w, outs = at(1)
        event = fresh(outs[-1]["challenge"])
        event["recheck"]["after"]["host"]["paths"]["other"] = {"forwarding": True}
        self.blocked(own.step(w, event, trust())[1])

    def test_tied_receive_stamps_are_ambiguous(self):
        w, outs = at(1)
        self.blocked(own.step(w, fresh(outs[-1]["challenge"], ms=(2, 2, 3)), trust())[1])

    def test_clock_has_room_for_the_entire_challenge(self):
        w, outs = at(0)
        event = happy()[0](w, outs)
        event["stamp"]["t_ns"] = own.MAX_NS - own.DEADLINE_NS + 1
        self.blocked(own.step(w, event, trust())[1])

    def test_modifying_authorization_after_check_prevents_request(self):
        for key in ("owner_read_sha256", "recheck_sha256", "authorized_ns"):
            with self.subTest(field=key):
                w, outs = at(2)
                auth = w["controller"]["authorization"]
                auth[key] = auth[key]+1 if key.endswith("_ns") else "a"*64
                self.blocked(own.step(w, happy()[2](w, outs), trust())[1])

    def test_bad_controller_fields_do_not_crash_or_authorize(self):
        for edit in ({"authorization": None}, {"consumed_ns": []}, {"reasons": [{}]},
                     {"reasons": ["private"]}, {"challenge": None}, {"request": None}):
            with self.subTest(field=next(iter(edit))):
                w, outs = at(3)
                w["controller"].update(edit)
                self.blocked(own.step(w, happy()[3](w, outs), trust())[1])

    def test_completed_restart_requires_same_basis(self):
        w, _ = at(4)
        other = prepared(canary_sha256=fx.sha("other-binary"))
        self.blocked(own.start(other, w["ledger"], trust("ctl-b"))[1])

    def test_even_a_consistently_rechained_history_must_match_vm_and_boot(self):
        # Semantic check independent of the test store. It is not proof of authenticity.
        for key, value in (("vm_id", fx.OTHER_ID), ("boot_id", OTHER_BOOT)):
            with self.subTest(field=key):
                _, _, held = positive()
                journal = held["ledger"]["journal"]
                journal[0][key] = journal[1][key] = value
                journal[1]["prev_sha256"] = digest(journal[0])
                journal[2]["prev_sha256"] = journal[2]["consumption_sha256"] = digest(journal[1])
                receipt = held["copy_receipt"]
                receipt["consumption_sha256"] = digest(journal[1])
                journal[2]["copy_receipt_sha256"] = digest(receipt)
                held["ledger"]["anchor"] = own.anchor_for(journal)
                self.assertNotEqual(appraise(held)["status"], "COMPLETE_PENDING_REVIEW")

    def test_positive_control_with_inclusive_deadline_and_later_copy(self):
        w, outs = at(2)
        w, out = own.step(w, {"kind": "consume", "stamp": stamp(5000)}, trust())
        self.assertEqual(requests([out]), 1)
        event = happy()[3](w, outs + [out])
        event["stamp"] = stamp(5100)
        _, out = own.step(w, event, trust())
        self.assertEqual(out["phase"], "COPIED")
        self.assertEqual(out["next_actions"], [{"verb": "PRESERVE"}])
