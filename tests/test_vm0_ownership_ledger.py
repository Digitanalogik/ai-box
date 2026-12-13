"""VM-0a ownership/2: one-time consumption, crash boundaries, restarts and duplicates.

A read request may only come from the transition that commits CONSUME. The
exhaustive search at the end walks every state the model can reach from the
positive control's start, with a fixed event alphabet plus replays of every
challenge and request it has released, until nothing new appears.
"""
import copy
import unittest

from lab.vm0 import fixtures as fx, ownership as own
from lab.vm0.strict import canonical, digest
from tests.test_vm0_ownership import (BOOT, MS, OTHER_BOOT, T0, Common, copy_receipt, drive,
                                      fresh, happy, prepared, requests, stamp, trust)

OTHER = "ctl-b"


def ops(store, attempt=fx.ATTEMPT):
    entries = own.verify(store)
    return None if entries is None else [e["op"] for e in entries if e["attempt_id"] == attempt]


def at(n, **kw):
    """World and outputs after the first n events of the positive control."""
    return drive(happy()[:n], **kw)


def chain(*specs):
    """A hand-built, correctly chained journal and its anchor."""
    journal = []
    for fields in specs:
        entry = {"schema": "vm0a-ledger/1", "index": len(journal),
                 "prev_sha256": digest(journal[-1]) if journal else own.GENESIS}
        entry.update(fields)
        journal.append(entry)
    return {"journal": journal, "anchor": own.anchor_for(journal)}


def issue_fields(attempt=fx.ATTEMPT, instance="ctl-a", cid="ch-0001", ch="c" * 64, t=T0):
    return {"op": "ISSUE", "attempt_id": attempt, "instance": instance, "challenge_id": cid,
            "challenge_sha256": ch, "basis_sha256": "b" * 64, "vm_id": fx.VM_ID, "boot_id": BOOT,
            "t_ns": t}


def consume_fields(attempt=fx.ATTEMPT, instance="ctl-a", ch="c" * 64, t=T0 + 4 * MS):
    return {"op": "CONSUME", "attempt_id": attempt, "instance": instance, "vm_id": fx.VM_ID,
            "challenge_sha256": ch, "authorization_sha256": "a" * 64, "boot_id": BOOT, "t_ns": t}


def restart(fault="none"):
    return {"kind": "restart", "fault": fault}


def every_event(world, outs):
    """Everything a controller or the network could still present, valid or replayed."""
    seen = [o.get("challenge") for o in outs if o.get("challenge")]
    reqs = [a for o in outs for a in o["next_actions"] if a.get("verb") == "COLLECT"]
    events = [{"kind": "challenge", "challenge_id": "ch-0009", "stamp": stamp(0)},
              {"kind": "consume", "stamp": stamp(4)}, {"kind": "lost", "stamp": stamp(6)},
              {"kind": "interrupt"}]
    events += [fresh(ch) for ch in seen]
    events += [{"kind": "response", "stamp": stamp(5), "copy_receipt": copy_receipt(r)} for r in reqs]
    return events


class Ledger(Common):
    def test_tampering_makes_the_ledger_uncertain(self):
        self.assertEqual(own.verify(own.empty_ledger()), [])
        world, _ = at(4)
        good = world["ledger"]
        self.assertEqual(ops(good), ["ISSUE", "CONSUME", "RECEIPT"])
        edits = [lambda s: s["journal"][1].update(index=5), lambda s: s["journal"][1].update(prev_sha256="0" * 64),
                 lambda s: s["journal"][0].update(t_ns=T0 + 1), lambda s: s["journal"][2].update(persisted=True),
                 lambda s: s["anchor"].update(generation=2), lambda s: s["anchor"].update(generation=4),
                 lambda s: s["anchor"].update(head_sha256="0" * 64), lambda s: s.pop("anchor"),
                 lambda s: s["journal"].pop(), lambda s: s["journal"].pop(0), lambda s: s.update(extra=1),
                 lambda s: s["journal"].__setitem__(1, None), lambda s: s.update(journal=tuple(s["journal"])),
                 lambda s: s["anchor"].update(generation=True), lambda s: s["journal"][0].update(op="DELETE")]
        for i, edit in enumerate(edits):
            with self.subTest(edit=i):
                store = copy.deepcopy(good)
                edit(store)
                self.assertIsNone(own.verify(store))

    def test_request_leaves_only_with_a_committed_consume(self):
        world, _ = at(2)
        ledger, auth = world["ledger"], world["controller"]["authorization"]
        proposal, f = own.consume(ledger, auth, trust(), stamp(4))
        self.assertFalse(f)
        self.assertEqual(ops(ledger), ["ISSUE"])                  # nothing changed yet
        new, released = own.commit(ledger, proposal)
        self.assertEqual(ops(new), ["ISSUE", "CONSUME"])
        req = released["request"]
        self.assertEqual((req["verb"], req["id"]), ("COLLECT", fx.VM_ID))    # immutable ID, no name
        self.assertEqual(req["consumption_sha256"], digest(new["journal"][-1]))
        self.assertEqual((req["authorization_sha256"], new["journal"][-1]["authorization_sha256"]),
                         (digest(auth), digest(auth)))
        moved, _ = own.commit(ledger, own._propose(ledger, own.verify(ledger),
                                                   {"op": "BLOCK", "attempt_id": "a0002",
                                                    "instance": "ctl-a"}, {}))
        self.assertEqual(own.commit(moved, proposal), (moved, None))  # the ledger moved on
        forged = [dict(proposal, base={"generation": 0, "head_sha256": own.GENESIS}),
                  dict(proposal, store=own.empty_ledger()), dict(proposal, entry_sha256="0" * 64),
                  dict(proposal, release=None), {k: v for k, v in proposal.items() if k != "release"},
                  dict(proposal, store=dict(proposal["store"], journal=proposal["store"]["journal"][1:]))]
        for i, p in enumerate(forged):
            with self.subTest(forged=i):
                self.assertEqual(own.commit(ledger, p), (ledger, None))

    def test_consumption_is_one_time(self):
        world, _ = at(3)
        auth = drive(happy()[:2])[0]["controller"]["authorization"]
        proposal, f = own.consume(world["ledger"], auth, trust(), stamp(4) | {"t_ns": T0 + 4 * MS + 1})
        self.assertIsNone(proposal)
        self.assertIn("lifecycle.duplicate_id", f.codes)
        self.assertIn("bound.collection_unauthorized", f.codes)
        proposal, f = own.consume(own.empty_ledger(), auth, trust(), stamp(4))
        self.assertIsNone(proposal)                                   # never issued here
        self.assertIn("lifecycle.out_of_order", f.codes)

    def test_concurrent_duplicates_commit_once(self):
        world, _ = at(2)
        ledger, auth = world["ledger"], world["controller"]["authorization"]
        first, _ = own.consume(ledger, auth, trust(), stamp(4))
        second, _ = own.consume(ledger, auth, trust(), stamp(4) | {"t_ns": T0 + 4 * MS + 7})
        for a, b in ((first, second), (second, first)):
            new, won = own.commit(ledger, a)
            self.assertIsNotNone(won)
            self.assertEqual(own.commit(new, b), (new, None))            # compare-and-swap fails
            again, f = own.consume(new, auth, trust(), stamp(4) | {"t_ns": T0 + 4 * MS + 9})
            self.assertIsNone(again)                                      # and a fresh retry is refused
            self.assertIn("lifecycle.duplicate_id", f.codes)
        ready, empty = prepared(), own.empty_ledger()
        one, _ = own.issue(empty, ready, trust(), stamp(0), "ch-0001")
        two, _ = own.issue(empty, ready, trust(instance=OTHER), stamp(0), "ch-0002")
        new, released = own.commit(empty, one)
        self.assertIsNotNone(released)
        self.assertEqual(own.commit(new, two), (new, None))
        late, f = own.issue(new, ready, trust(instance=OTHER), stamp(1), "ch-0003")
        self.assertIsNone(late)
        self.assertIn("lifecycle.duplicate_id", f.codes)                  # one challenge per attempt

    def test_consume_rejects_another_instance_boot_time_or_basis(self):
        world, _ = at(2)
        ledger, auth = world["ledger"], world["controller"]["authorization"]
        for t in (trust(instance=OTHER), trust(boot_id=OTHER_BOOT)):
            self.assertIn("lifecycle.out_of_order", own.consume(ledger, auth, t, stamp(4))[1].codes)
        for s in (stamp(3), stamp(5_001), stamp(4, boot=OTHER_BOOT), None, {"boot_id": BOOT, "t_ns": True}):
            with self.subTest(stamp=s):
                proposal, f = own.consume(ledger, auth, trust(), s)
                self.assertIsNone(proposal)
                self.assertIn("bound.collection_unauthorized", f.codes)
        basis = auth["basis"]
        edits = [{"basis": dict(basis, vm_id=fx.OTHER_ID)}, {"challenge_sha256": "f" * 64},
                 {"issued_ns": T0 - MS, "deadline_ns": T0 - MS + own.DEADLINE_NS},
                 {"basis": dict(basis, evidence_sha256="e" * 64)}]
        for edit in edits:
            with self.subTest(edit=sorted(edit)):
                proposal, f = own.consume(ledger, dict(auth, **edit), trust(), stamp(4))
                self.assertIsNone(proposal)
                self.assertIn("lifecycle.contradictory", f.codes)
        other = dict(auth, basis=dict(basis, attempt_id="a0002", planned_name="vm0a-a0002"))
        self.assertIn("lifecycle.out_of_order", own.consume(ledger, other, trust(), stamp(4))[1].codes)
        for bad in (None, {}, dict(auth, consumed=True), dict(auth, authorized_ns=T0)):
            self.assertIn("bound.collection_unauthorized", own.consume(ledger, bad, trust(), stamp(4))[1].codes)

    def test_grammar_rejects_impossible_histories(self):
        receipt = {"op": "RECEIPT", "attempt_id": fx.ATTEMPT, "instance": "ctl-a",
                   "consumption_sha256": "d" * 64, "copy_receipt_sha256": "e" * 64}
        block = {"op": "BLOCK", "attempt_id": fx.ATTEMPT, "instance": OTHER}
        bad = [(consume_fields(),), (issue_fields(), issue_fields(cid="ch-0002")),
               (issue_fields(), consume_fields(), consume_fields()), (issue_fields(), dict(receipt)),
               (block, issue_fields()), (issue_fields(), consume_fields(instance=OTHER)),
               (issue_fields(), consume_fields(ch="f" * 64)), (issue_fields(), consume_fields(t=T0)),
               (issue_fields(), issue_fields(attempt="a0002")), (issue_fields(), consume_fields(), receipt),
               (block, block)]
        for i, specs in enumerate(bad):
            with self.subTest(history=i):
                self.assertIsNone(own.verify(chain(*specs)))
        store = chain(issue_fields(), consume_fields())
        good_receipt = dict(receipt, consumption_sha256=digest(store["journal"][1]))
        for specs in ((issue_fields(), block), (block,), (issue_fields(), consume_fields(), good_receipt, block),
                      (issue_fields(), issue_fields(attempt="a0002", cid="ch-0002"))):
            self.assertIsNotNone(own.verify(chain(*specs)))


class Crashes(Common):
    def assert_never_requests_again(self, world, t):
        """Every event a controller or the network could still present: no request."""
        for ev in every_event(world, at(4)[1]) + [restart(f) for f in own.FAULTS]:
            w, out = own.step(world, ev, t if ev["kind"] != "restart" else trust(instance="ctl-c"))
            self.check(out)
            self.assertNotIn("COLLECT", [a.get("verb") for a in out["next_actions"]], ev["kind"])

    def test_lost_response_or_interrupted_copy_never_repeats(self):
        for ev, code in (({"kind": "lost", "stamp": stamp(9)}, "bound.receipt_mismatch"),
                         ({"kind": "interrupt"}, "lifecycle.collection_transport_error")):
            with self.subTest(kind=ev["kind"]):
                world, outs = drive(happy()[:3] + [ev])
                self.preserve_only(outs[-1], code)
                self.assertEqual(requests(outs), 1)
                self.assertEqual(ops(world["ledger"]), ["ISSUE", "CONSUME", "BLOCK"])
                self.assert_never_requests_again(world, trust())
                world, outs = drive(happy()[:3] + [ev] + happy())       # the whole flow again
                self.assertEqual(requests(outs), 1)

    def test_partial_or_ambiguous_copy_preserves_only(self):
        req = lambda o: o[-1]["next_actions"][0]
        edits = [({"transport_rc": 1}, "lifecycle.collection_transport_error"),
                 ({"host_copy": {"bytes": 2048, "sha256": fx.sha("bundle")}}, "lifecycle.collection_mismatch"),
                 ({"host_copy": {"bytes": 4096, "sha256": fx.sha("partial")}}, "lifecycle.collection_mismatch"),
                 ({"consumption_sha256": "0" * 64}, "bound.receipt_mismatch"),
                 ({"authorization_sha256": "0" * 64}, "bound.receipt_mismatch"),
                 ({"attempt_id": "a0002"}, "lifecycle.contradictory"),
                 ({"vm_id": fx.OTHER_ID}, "lifecycle.contradictory"),
                 ({"plan_sha256": "0" * 64}, "lifecycle.contradictory"),
                 ({"complete": True}, "lifecycle.unexpected_field"),
                 ({"guest_manifest": None}, "lifecycle.missing_evidence"),
                 ({"transport_rc": True}, "lifecycle.missing_evidence")]
        for edit, code in edits:
            with self.subTest(edit=sorted(edit)):
                ev = lambda w, o, edit=edit: {"kind": "response", "stamp": stamp(5),
                                              "copy_receipt": copy_receipt(req(o), **edit)}
                world, outs = drive(happy()[:3] + [ev])
                self.preserve_only(outs[-1], code)
                self.assertEqual(requests(outs), 1)
                self.assertEqual(ops(world["ledger"]), ["ISSUE", "CONSUME", "BLOCK"])
        for s in (stamp(4), stamp(3), stamp(5, boot=OTHER_BOOT)):           # no later than the request
            ev = lambda w, o, s=s: {"kind": "response", "stamp": s, "copy_receipt": copy_receipt(req(o))}
            self.preserve_only(drive(happy()[:3] + [ev])[1][-1], "lifecycle.out_of_order")

    def test_each_crash_boundary_with_each_storage_fault(self):
        # n: events applied before the crash. 1, 3 and 4 leave a ledger write in flight.
        expected = {(0, "journal_behind"): "PRESERVE_ONLY", (1, "none"): "PRESERVE_ONLY",
                    (1, "lost_write"): "READY", (4, "none"): "COPIED"}
        for n in range(5):
            for fault in own.FAULTS:
                with self.subTest(events=n, fault=fault):
                    world, outs = at(n)
                    world, out = own.step(world, restart(fault), trust(instance=OTHER))
                    phase = expected.get((n, fault), "READY" if n == 0 else "PRESERVE_ONLY")
                    self.assertEqual(out["phase"], phase)
                    self.check(out)
                    before = requests(outs)
                    self.assertEqual(before, 1 if n >= 3 else 0)
                    _, more = self._continue(at(n)[0], fault)
                    total = before + requests(more)
                    self.assertLessEqual(total, 1)
                    self.assertEqual(total, 1 if n >= 3 or phase == "READY" else 0)

    def _continue(self, world, fault):
        """Crash, restart as a new instance and present the whole positive control again."""
        t = trust(instance=OTHER)
        world, out = own.step(world, restart(fault), t)
        outs = [out]
        for ev in happy():
            world, out = own.step(world, ev(world, outs), t)
            outs.append(out)
        return world, outs[1:]

    def test_restart_resumes_nothing_and_needs_a_new_instance(self):
        for n in (1, 2, 3):
            world, _ = at(n)
            world, out = own.step(world, restart(), trust(instance=OTHER))
            self.preserve_only(out, "bound.collection_unauthorized")
            self.assert_never_requests_again(world, trust(instance=OTHER))
        world, _ = at(4)
        world, out = own.step(world, restart(), trust(instance=OTHER))
        self.assertEqual((out["phase"], out["next_actions"]), ("COPIED", [{"verb": "PRESERVE"}]))
        self.assert_never_requests_again(world, trust(instance=OTHER))
        for t in (trust(), trust(observer=None), None):                 # the same or no instance
            self.preserve_only(own.step(at(2)[0], restart(), t)[1], "lifecycle.untrusted_source")

    def test_uncertain_ledger_stays_uncertain(self):
        for fault in ("journal_ahead", "torn", "journal_behind"):
            with self.subTest(fault=fault):
                world, _ = at(3)
                world, out = own.step(world, restart(fault), trust(instance=OTHER))
                self.preserve_only(out, "lifecycle.missing_evidence")
                self.assertIsNone(own.verify(world["ledger"]))
                world, out = own.step(world, restart(), trust(instance="ctl-c"))
                self.preserve_only(out, "lifecycle.missing_evidence")
                self.assert_never_requests_again(world, trust(instance="ctl-c"))

    def test_trust_must_match_the_running_instance(self):
        for t in (trust(instance=OTHER), trust(observer=None), trust(boot_id="x"), None):
            world, out = own.step(at(2)[0], {"kind": "consume", "stamp": stamp(4)}, t)
            self.preserve_only(out, "lifecycle.untrusted_source")
            self.assertEqual(ops(world["ledger"]), ["ISSUE", "BLOCK"])

    def test_failures_are_journaled_before_anything_else(self):
        world, outs = drive([{"kind": "consume", "stamp": stamp(4)}])         # out of order
        self.preserve_only(outs[-1], "lifecycle.out_of_order")
        self.assertEqual(ops(world["ledger"]), ["BLOCK"])
        kept, out = own.step(world, restart(), trust(instance=OTHER))
        self.preserve_only(out)
        # A crash that loses the BLOCK write is a crash before the failing event:
        # nothing durable happened, so a new instance may start from READY.
        lost, out = own.step(world, restart("lost_write"), trust(instance=OTHER))
        self.assertEqual(out["phase"], "READY")

    def test_malformed_events_and_worlds(self):
        world, _ = at(2)
        for ev in (None, {}, {"kind": "delete"}, {"kind": "consume"}, {"kind": ["consume"]},
                   {"kind": "consume", "stamp": stamp(4), "approved": True}, "consume"):
            with self.subTest(event=ev):
                w, out = own.step(world, ev, trust())
                self.preserve_only(out)
        for edit in ({"phase": "DONE"}, {"reasons": None}):
            broken = copy.deepcopy(world)
            broken["controller"].update(edit)
            self.preserve_only(own.step(broken, {"kind": "consume", "stamp": stamp(4)}, trust())[1])
        for broken in (None, {}, dict(world, schema="x"), dict(world, inflight=1)):
            self.preserve_only(own.step(broken, {"kind": "consume", "stamp": stamp(4)}, trust())[1])
        w, out = own.step(world, {"kind": "restart", "fault": "unknown"}, trust(instance=OTHER))
        self.preserve_only(out, "lifecycle.missing_evidence")
        w, out = own.step(world, {"kind": "restart"}, trust(instance=OTHER))
        self.preserve_only(out, "lifecycle.missing_evidence")
        self.assertEqual(own.start(None, own.empty_ledger(), trust())[1]["phase"], "PRESERVE_ONLY")
        self.assertEqual(own.start(prepared(n=7), own.empty_ledger(), trust())[1]["phase"], "PRESERVE_ONLY")


class Exhaustive(Common):
    """Every reachable state under every event, until nothing new appears.

    Faults are applied after the transition that wrote the entry, so a request
    released together with a write that is later lost still counts. That
    over-approximates the sends and keeps the bound conservative.
    """

    def alphabet(self, challenges, reqs):
        events = [({"kind": "challenge", "challenge_id": cid, "stamp": stamp(0)}, "same")
                  for cid in ("ch-0001", "ch-0002")]
        events += [({"kind": "consume", "stamp": stamp(4)}, "same"), ({"kind": "consume", "stamp": stamp(4)}, "other"),
                   ({"kind": "lost", "stamp": stamp(6)}, "same"), ({"kind": "interrupt"}, "same")]
        events += [(restart(f), "restart") for f in own.FAULTS]
        events += [(fresh(ch), "same") for ch in challenges]
        events += [({"kind": "response", "stamp": stamp(5), "copy_receipt": copy_receipt(r)}, "same")
                   for r in reqs]
        return events

    def search(self, challenges, reqs):
        start, out = own.start(prepared(), own.empty_ledger(), trust())
        self.check(out)
        frontier, seen = [(start, 0)], {canonical(start) + b"\x00"}
        found_ch, found_req, stats = list(challenges), list(reqs), {"transitions": 0, "copied": 0}
        events = self.alphabet(challenges, reqs)
        while frontier:
            nxt = []
            for world, sent in frontier:
                c = world["controller"]
                mine = c["instance"] or "ctl-a"
                for ev, who in events:
                    if who == "restart":
                        t = trust(instance=OTHER if mine == "ctl-a" else "ctl-a")
                    else:
                        t = trust(instance=OTHER if (who == "other") == (mine == "ctl-a") else "ctl-a")
                    w, out = own.step(world, ev, t)
                    stats["transitions"] += 1
                    self.check(out)
                    collects = [a for a in out["next_actions"] if a.get("verb") == "COLLECT"]
                    for a in out["next_actions"]:
                        self.assertTrue(a == {"verb": "PRESERVE"} or a in collects, a)
                    if collects:
                        self.assertEqual(len(collects), 1)
                        a = collects[0]
                        entries = own.verify(w["ledger"])
                        self.assertEqual(sorted(a), sorted(own.REQUEST))
                        self.assertEqual(a["id"], fx.VM_ID)
                        self.assertEqual(entries[-1]["op"], "CONSUME")       # released with its commit
                        self.assertEqual(a["consumption_sha256"], digest(entries[-1]))
                        self.assertNotIn("CONSUME", ops(world["ledger"]) or [])
                        if a not in found_req:
                            found_req.append(a)
                    if out.get("challenge") and out["challenge"] not in found_ch:
                        found_ch.append(out["challenge"])
                    total = sent + len(collects)
                    self.assertLessEqual(total, 1, (ev["kind"], c["phase"]))
                    if w["controller"]["phase"] == "COPIED":
                        stats["copied"] += 1
                    key = canonical(w) + bytes([total])
                    if key not in seen:
                        seen.add(key)
                        nxt.append((w, total))
            frontier = nxt
        stats["states"] = len(seen)
        return found_ch, found_req, stats

    def test_no_reachable_trace_sends_a_second_request(self):
        challenges, reqs, rounds = [], [], 0
        while True:
            rounds += 1
            found_ch, found_req, stats = self.search(challenges, reqs)
            if len(found_ch) == len(challenges) and len(found_req) == len(reqs):
                break
            challenges, reqs = found_ch, found_req
        self.assertGreaterEqual(rounds, 2)
        self.assertGreaterEqual(len(challenges), 2)      # issued by both instances across restarts
        self.assertGreaterEqual(len(reqs), 2)
        self.assertGreater(stats["copied"], 0)           # the positive control is reachable
        self.assertGreater(stats["states"], 200)


if __name__ == "__main__":
    unittest.main()
