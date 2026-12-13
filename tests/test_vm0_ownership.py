"""VM-0a ownership/2: the recomputed basis, the challenge and the fresh evidence.

Builders here act as the controller's trusted configuration and as an honest
observer. They use fixture constants and the v2 reservation builders, never
values taken from the module under test. Everything is synthetic.
"""
import ast
import copy
import json
import re
from pathlib import Path
import unittest

from lab.vm0 import fixtures as fx, ownership as own
from lab.vm0.reasons import REASONS
from lab.vm0.strict import digest
from tests.test_vm0_bound import references
from tests.test_vm0_bound_prefix import allocation, capture, reservation

ROOT = Path(__file__).resolve().parents[1]
T0, MS = 40_000_000_000, 1_000_000            # controller monotonic clock at the challenge
BOOT = "6f1d2c3b-4a59-4687-9abc-def012345678"
OTHER_BOOT = "0b0b0b0b-1c1c-4d2d-8e3e-4f5f6a7b8c9d"
OBSERVER, EPOCH = "obs-0001", 7
CANARY = fx.sha("canary-executable")           # reserved apart from the read-only target
INVARIANTS = {"runtime_verified": False, "release_enabled": False, "advance": False,
              "recommend_vm1": False, "completeness": "UNPROVEN", "label": "SIMULATED",
              "live_collection_authorized": False, "actual_collection": False}
ODD = (None, True, False, 0, -1, 1.5, "", "X", [], {}, "a" * 300)


def trust(instance="ctl-a", **edit):
    """The controller's own configuration and channel identity, never read from a payload."""
    t = {"observer": OBSERVER, "channel_epoch": EPOCH, "boot_id": BOOT, "instance": instance}
    t.update(edit)
    return t


def stamp(ms, boot=BOOT):
    """A reading of the controller's monotonic clock, ms after the challenge."""
    return {"boot_id": boot, "t_ns": T0 + ms * MS}


def prefix(n=8, observations=None):
    obs, raw = fx.stages()
    a, _ = fx.attempt(observations=(observations if observations is not None else obs)[:n],
                      preserve=False)
    return a, raw


def captures():
    return {"idle": capture("idle"), "erofs": capture("erofs")}


def prepared(n=8, **edit):
    a, raw = prefix(n)
    args = {"attempt": a, "raw_windows": raw, "reservation": reservation(),
            "allocation": allocation(), "captures": captures(), "canary_sha256": CANARY}
    args.update(edit)
    return own.prepare(**args)


def challenge(ready=None, challenge_id="ch-0001", ms=0, t=None):
    """A challenge issued and committed by the controller on an empty ledger."""
    ledger = own.empty_ledger()
    proposal, f = own.issue(ledger, ready or prepared(), t or trust(), stamp(ms), challenge_id)
    assert not f, f.codes
    ledger, released = own.commit(ledger, proposal)
    return released["challenge"], ledger


def owner_read(ch, **edit):
    rec = {"schema": "vm0a-owner-read/1", "challenge_sha256": digest(ch), "observer": OBSERVER,
           "channel_epoch": EPOCH, "vm_id": fx.VM_ID, "name": "vm0a-" + fx.ATTEMPT,
           "owner_nonce": fx.NONCE, "host_key_fp": fx.HOST_KEY}
    rec.update(edit)
    return rec


def recheck(ch, **edit):
    iso = fx.stages()[0][4]
    rec = {"schema": "vm0a-recheck/1", "challenge_sha256": digest(ch), "observer": OBSERVER,
           "channel_epoch": EPOCH, "id": fx.VM_ID, "cut": iso["cut"], "after": iso["after"],
           "channel": {"kind": "ssh", "transport_rc": 0, "host_key_fp": fx.HOST_KEY, "mac": fx.MGMT},
           "identity": {"vm_id": fx.VM_ID}}
    rec.update(edit)
    return rec


def fresh(ch, owner=None, check=None, ms=(1, 2, 3)):
    """The authorize event: both responses and the controller's receive stamps."""
    return {"kind": "authorize", "owner_read": owner if owner is not None else owner_read(ch),
            "owner_read_stamp": stamp(ms[0]), "recheck": check if check is not None else recheck(ch),
            "recheck_stamp": stamp(ms[1]), "stamp": stamp(ms[2])}


def authorize(ready, ch, event=None, t=None):
    ev = event or fresh(ch)
    args = (ready, ch, ev["owner_read"], ev["owner_read_stamp"], ev["recheck"],
            ev["recheck_stamp"], ev["stamp"], t or trust())
    before = copy.deepcopy(args)
    out = own.authorize(*args)
    assert before == args, "authorize changed its input"
    return out


def copy_receipt(request, **edit):
    plan, _ = references()
    rec = {"schema": "vm0a-copy-receipt/1", "attempt_id": fx.ATTEMPT, "vm_id": fx.VM_ID,
           "plan_sha256": digest(plan), "authorization_sha256": request["authorization_sha256"],
           "consumption_sha256": request["consumption_sha256"], "transport_rc": 0,
           "guest_manifest": {"files": 6, "bytes": 4096, "sha256": fx.sha("bundle")},
           "host_copy": {"bytes": 4096, "sha256": fx.sha("bundle")}}
    rec.update(edit)
    return rec


STALE = {"verb": "COLLECT", "id": fx.VM_ID, "authorization_sha256": "0" * 64,
         "consumption_sha256": "0" * 64}


def released(outs, key):
    """The latest challenge or read request that the controller released, if any."""
    for o in reversed(outs):
        if key == "challenge" and o.get("challenge"):
            return o["challenge"]
        found = [a for a in o["next_actions"] if a.get("verb") == "COLLECT"]
        if key == "request" and found:
            return found[0]
    return None


def happy():
    """Events of the positive control. The observer answers what was released last."""
    return [lambda w, o: {"kind": "challenge", "challenge_id": "ch-0001", "stamp": stamp(0)},
            lambda w, o: fresh(released(o, "challenge") or {}),
            lambda w, o: {"kind": "consume", "stamp": stamp(4)},
            lambda w, o: {"kind": "response", "stamp": stamp(5),
                          "copy_receipt": copy_receipt(released(o, "request") or STALE)}]


def drive(events, ready=None, ledger=None, t=None):
    """Start a controller and apply events in order. Returns (world, outputs)."""
    world, out = own.start(ready or prepared(), ledger or own.empty_ledger(), t or trust())
    outs = [out]
    for ev in events:
        ev = ev(world, outs) if callable(ev) else ev
        before = copy.deepcopy(world)
        world2, out = own.step(world, ev, t or trust())
        assert before == world, "step changed its input"
        world = world2
        outs.append(out)
    return world, outs


def requests(outs):
    return sum(a.get("verb") == "COLLECT" for o in outs for a in o["next_actions"])


class Common(unittest.TestCase):
    def check(self, out):
        for key, value in INVARIANTS.items():
            self.assertEqual(out[key], value, key)
        self.assertTrue(all(code in REASONS for code in out["reasons"]))
        s = own.summarize(out)
        for key, value in INVARIANTS.items():
            self.assertEqual(s[key], value, key)
        self.assertEqual(s["destructive_actions"], 0)

    def denied(self, result, *codes):
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIsNone(result.get("authorization"))
        self.assertIn("bound.collection_unauthorized", result["reasons"])
        for code in codes:
            self.assertIn(code, result["reasons"])
        self.assertTrue(all(code in REASONS for code in result["reasons"]))

    def preserve_only(self, out, *codes):
        self.check(out)
        self.assertEqual((out["phase"], out["status"]), ("PRESERVE_ONLY", "BLOCKED"))
        self.assertEqual(out["next_actions"], [{"verb": "PRESERVE"}])   # local, no target
        for code in codes:
            self.assertIn(code, out["reasons"])


class Basis(Common):
    def test_basis_binds_the_recomputed_prefix(self):
        ready = prepared()
        self.assertEqual(ready["status"], "READY", ready["reasons"])
        b = ready["basis"]
        plan, _ = references()
        obs = prefix()[0]["observations"]
        self.assertEqual((b["attempt_id"], b["planned_name"], b["vm_id"], b["host_key_fp"], b["owner_nonce"]),
                         (fx.ATTEMPT, "vm0a-" + fx.ATTEMPT, fx.VM_ID, fx.HOST_KEY, fx.NONCE))
        self.assertEqual(b["plan_sha256"], digest(plan))
        self.assertEqual(b["approval_sha256"], digest(fx.approval()))       # measured at preflight
        self.assertEqual((b["target_sha256"], b["canary_sha256"]), (fx.sha("canary"), CANARY))
        self.assertEqual([(p["case"], p["seq"]) for p in b["pair"]], [("idle", 7), ("erofs", 8)])
        self.assertEqual([p["window_sha256"] for p in b["pair"]],
                         [captures()["idle"]["sha256"], captures()["erofs"]["sha256"]])
        self.assertEqual([p["runtime_id"] for p in b["pair"]],
                         [fx.CASES["idle"]["cid"], fx.CASES["erofs"]["cid"]])
        self.assertEqual(b["captures_sha256"], digest(captures()))
        self.assertEqual((b["after_seq"], b["evidence_sha256"]), (8, digest(fx.refs(obs))))
        self.assertTrue(own.basis_ok(b))

    def test_basis_names_no_future_receipt(self):
        b = prepared()["basis"]
        flat = json.dumps(b)
        self.assertNotIn(fx.sha("bundle"), flat)          # the later collection digest
        self.assertFalse(any("receipt" in k or "collection" in k for k in b))
        self.assertFalse(own.basis_ok(dict(b, receipt_sha256=digest(references()[1]))))

    def test_nothing_is_prepared_before_both_captures(self):
        for n in range(1, 8):
            with self.subTest(observations=n):
                self.denied(prepared(n=n))
        self.denied(prepared(n=7, captures={"idle": capture("idle")}), "lifecycle.out_of_order")
        self.denied(prepared(n=7), "bound.window_unbound")           # a receipt from the future
        self.denied(prepared(captures={"idle": capture("idle")}), "lifecycle.missing_evidence")
        self.denied(prepared(captures=None), "lifecycle.missing_evidence")
        a, raw = fx.attempt(observations=fx.stages()[0][:9], preserve=False)     # after the copy
        self.denied(own.prepare(a, raw, reservation(), allocation(), captures(), CANARY),
                    "lifecycle.out_of_order")

    def test_canary_executable_digest_is_separate(self):
        self.denied(prepared(canary_sha256=None), "bound.plan_missing")
        for value in (fx.sha("canary"), digest(fx.approval()), "A" * 64, CANARY[:63], True, 7):
            with self.subTest(value=value):
                self.denied(prepared(canary_sha256=value), "bound.plan_mismatch")

    def test_prefix_failures_and_swaps_block(self):
        caps = captures()
        swapped = {"idle": caps["erofs"], "erofs": caps["idle"]}
        _, raw = prefix()
        crossed = dict(zip(sorted(raw), reversed([raw[k] for k in sorted(raw)])))
        for edit in ({"allocation": allocation(vm=fx.OTHER_ID)}, {"allocation": None},
                     {"reservation": reservation("a0002")}, {"reservation": None},
                     {"captures": swapped}, {"captures": dict(caps, extra=caps["idle"])},
                     {"raw_windows": crossed}, {"raw_windows": dict(raw, extra=[b"x"])}):
            with self.subTest(edit=sorted(edit)):
                self.denied(prepared(**edit))

    def test_unknown_duplicate_and_wrong_typed_fields(self):
        b = prepared()["basis"]
        bad = [dict(b, extra=1), {k: v for k, v in b.items() if k != "after_seq"},
               dict(b, after_seq=True), dict(b, after_seq=8.0), dict(b, schema="vm0a-basis/2"),
               dict(b, pair=list(reversed(b["pair"]))), dict(b, pair=[b["pair"][0], b["pair"][0]]),
               dict(b, pair=b["pair"] + b["pair"][:1]), dict(b, canary_sha256=b["target_sha256"])]
        for name in ("case_attempt_id", "runtime_id", "source_epoch", "window_ref", "window_sha256"):
            pair = copy.deepcopy(b["pair"])
            pair[1][name] = pair[0][name]                    # a shared identity
            bad.append(dict(b, pair=pair))
        for i, candidate in enumerate(bad):
            with self.subTest(i=i):
                self.assertFalse(own.basis_ok(candidate))

    def test_strict_json_for_records_that_arrive_as_bytes(self):
        rec = owner_read(challenge()[0])
        raw = json.dumps(rec, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(own.load(raw), rec)
        dup = raw[:-1] + b',"owner_nonce":"' + b"2" * 64 + b'"}'
        for text in (dup, raw.replace(b",", b", "), b'{"a":NaN}', b'{"a":1e999}', raw + b" ",
                     b"\xff", "x".encode() * (own.MAX_RECORD + 1), raw.decode()):
            with self.subTest(text=text[:20]):
                self.assertIsNone(own.load(text))

    def test_prepare_never_changes_its_input(self):
        a, raw = prefix()
        args = (a, raw, reservation(), allocation(), captures(), CANARY)
        before = copy.deepcopy(args)
        own.prepare(*args)
        self.assertEqual(before, args)


class Freshness(Common):
    def setUp(self):
        self.ready = prepared()
        self.ch, _ = challenge(self.ready)

    def test_fresh_evidence_authorizes_once_bound(self):
        r = authorize(self.ready, self.ch)
        self.assertEqual(r["status"], "AUTHORIZED", r["reasons"])
        a = r["authorization"]
        self.assertTrue(own.authorization_ok(a))
        self.assertEqual(a["basis"], self.ready["basis"])
        self.assertEqual((a["challenge_sha256"], a["owner_read_sha256"], a["recheck_sha256"]),
                         (digest(self.ch), digest(owner_read(self.ch)), digest(recheck(self.ch))))
        self.assertEqual((a["observer"], a["channel_epoch"], a["boot_id"], a["instance"]),
                         (OBSERVER, EPOCH, BOOT, "ctl-a"))
        self.assertEqual((a["issued_ns"], a["deadline_ns"], a["authorized_ns"]),
                         (T0, T0 + own.DEADLINE_NS, T0 + 3 * MS))
        self.assertEqual(self.ch["deadline_ns"] - self.ch["issued_ns"], 5_000_000_000)

    def test_missing_observer_blocks(self):
        t = trust()
        del t["observer"]
        self.denied(authorize(self.ready, self.ch, t=t), "lifecycle.untrusted_source")
        self.denied(authorize(self.ready, self.ch, t=trust(observer=None)), "lifecycle.untrusted_source")
        for name, build in (("owner", owner_read), ("check", recheck)):
            for value in (None, "obs-0002"):
                with self.subTest(record=name, observer=value):
                    ev = fresh(self.ch, **{name: build(self.ch, observer=value)})
                    self.denied(authorize(self.ready, self.ch, ev), "lifecycle.untrusted_source")
            rec = build(self.ch)
            del rec["observer"]
            self.denied(authorize(self.ready, self.ch, fresh(self.ch, **{name: rec})),
                        "lifecycle.missing_evidence")

    def test_observer_and_epoch_come_from_trusted_input(self):
        for t in (trust(observer="obs-0002"), trust(channel_epoch=8)):
            self.denied(authorize(self.ready, self.ch, t=t), "lifecycle.untrusted_source")
        for name, build in (("owner", owner_read), ("check", recheck)):
            ev = fresh(self.ch, **{name: build(self.ch, channel_epoch=6)})
            self.denied(authorize(self.ready, self.ch, ev), "lifecycle.untrusted_source")

    def test_changed_owner_blocks(self):
        for edit, code in (({"owner_nonce": "2" * 64}, "lifecycle.owner_changed"),
                           ({"vm_id": fx.OTHER_ID}, "lifecycle.id_changed"),
                           ({"host_key_fp": "SHA256:" + "B" * 43}, "lifecycle.host_key_mismatch"),
                           ({"name": "vm0a-a0002"}, "lifecycle.contradictory")):
            with self.subTest(edit=edit):
                ev = fresh(self.ch, owner=owner_read(self.ch, **edit))
                self.denied(authorize(self.ready, self.ch, ev), code)

    def test_stale_evidence_blocks(self):
        older, _ = challenge(self.ready, challenge_id="ch-0000", ms=-30_000)
        for name, build in (("owner", owner_read), ("check", recheck)):
            ev = fresh(self.ch, **{name: build(older)})              # bound to an older challenge
            self.denied(authorize(self.ready, self.ch, ev), "lifecycle.out_of_order")
        for ms in ((0, 2, 3), (-1, 2, 3), (1, 0, 3), (1, -5_000, 3),     # at or before the challenge
                   (5_001, 5_002, 5_003), (1, 5_001, 5_002),            # after the deadline
                   (1, 2, 2), (2, 1, 1), (1, 2, 5_001)):                # authorize not after both
            with self.subTest(ms=ms):
                self.denied(authorize(self.ready, self.ch, fresh(self.ch, ms=ms)), "lifecycle.out_of_order")
        self.assertEqual(authorize(self.ready, self.ch, fresh(self.ch, ms=(4_998, 4_999, 5_000)))["status"],
                         "AUTHORIZED")                                   # the deadline itself is inside

    def test_replayed_or_foreign_challenge_blocks(self):
        other_ready = prepared(reservation=reservation("a0002"))
        self.assertEqual(other_ready["status"], "BLOCKED")        # the a0001 attempt cannot carry a0002
        replay, _ = challenge(self.ready, challenge_id="ch-0001", ms=-1)       # same ID, earlier issue
        self.denied(authorize(self.ready, self.ch, fresh(replay)), "lifecycle.out_of_order")
        for edit in ({"attempt_id": "a0002"}, {"vm_id": fx.OTHER_ID}, {"basis_sha256": "0" * 64}):
            with self.subTest(edit=edit):
                ch = dict(self.ch, **edit)
                self.denied(authorize(self.ready, ch, fresh(ch)), "lifecycle.contradictory")

    def test_swapped_case_blocks(self):
        for name in ("window_sha256", "runtime_id", "case_attempt_id"):
            b = copy.deepcopy(self.ready["basis"])
            b["pair"][0][name], b["pair"][1][name] = b["pair"][1][name], b["pair"][0][name]
            with self.subTest(swapped=name):
                self.assertTrue(own.basis_ok(b))              # well formed, but not what was issued
                self.denied(authorize(dict(self.ready, basis=b), self.ch), "lifecycle.contradictory")
        for edit in ({"case": "erofs"}, {"seq": 8}):
            b = copy.deepcopy(self.ready["basis"])
            b["pair"][0].update(edit)
            self.assertFalse(own.basis_ok(b))
        obs, raw = fx.stages()
        first, second = copy.deepcopy(obs[6]), copy.deepcopy(obs[7])
        first["seq"], second["seq"] = 8, 7
        reordered = obs[:6] + [second, first]
        a, _ = fx.attempt(observations=reordered, preserve=False)
        r = own.prepare(a, raw, reservation(), allocation(), captures(), CANARY)
        self.assertEqual(r["status"], "READY")                     # either order is a valid run ...
        self.assertNotEqual(digest(r["basis"]), digest(self.ready["basis"]))  # ... with another basis
        self.denied(authorize(r, self.ch), "lifecycle.contradictory")

    def test_mismatched_digests_block(self):
        for name, build, key in (("owner", owner_read, "challenge_sha256"),
                                 ("check", recheck, "challenge_sha256")):
            ev = fresh(self.ch, **{name: build(self.ch, **{key: "f" * 64})})
            self.denied(authorize(self.ready, self.ch, ev), "lifecycle.contradictory")
        b = dict(self.ready["basis"], evidence_sha256="e" * 64)
        self.denied(authorize(dict(self.ready, basis=b), self.ch), "bound.plan_mismatch")

    def test_clock_ambiguity_blocks(self):
        for t in (trust(boot_id=OTHER_BOOT), trust(instance="ctl-b")):
            self.denied(authorize(self.ready, self.ch, t=t), "lifecycle.out_of_order")
        for field in ("owner_read_stamp", "recheck_stamp", "stamp"):
            for value in ({"boot_id": OTHER_BOOT, "t_ns": T0 + MS}, {"t_ns": T0 + MS},
                          {"boot_id": BOOT}, {"boot_id": BOOT, "t_ns": float(T0 + MS)},
                          {"boot_id": BOOT, "t_ns": True}, {"boot_id": BOOT, "t_ns": 0},
                          {"boot_id": BOOT, "t_ns": T0 + MS, "trusted": True}, None):
                with self.subTest(field=field, value=value):
                    ev = dict(fresh(self.ch), **{field: value})
                    self.denied(authorize(self.ready, self.ch, ev), "lifecycle.out_of_order")
        for edit in ({"deadline_ns": T0 + own.DEADLINE_NS + 1}, {"deadline_ns": T0 + 60 * 10 ** 9},
                     {"issued_ns": T0 - 1}):
            ch = dict(self.ch, **edit)
            self.denied(authorize(self.ready, ch, fresh(ch)), "lifecycle.out_of_order")

    def test_second_isolation_and_management_check(self):
        cases = (
            (("cut", "link"), "up", "isolation.link_not_down"),
            (("after", "host", "link"), "up", "isolation.link_not_down"),
            (("after", "host", "paths", "ipv6", "forwarding"), True, "isolation.route_present"),
            (("after", "probes", 0, "result"), "connected", "isolation.still_connected"),
            (("after", "probes", 1, "result"), "timeout", "isolation.ambiguous_negative"),
            (("after", "probes", 0, "transport_rc"), 255, "isolation.transport_error"),
            (("after", "probes", 0, "target"), "name", "isolation.name_target"),
            (("after", "host", "source"), "guest", "isolation.untrusted_source"),
            (("after", "management", "host_key_fp"), "SHA256:" + "B" * 43, "isolation.management_unhealthy"),
            (("channel", "transport_rc"), 1, "lifecycle.management_unhealthy"),
            (("channel", "mac"), fx.INET, "lifecycle.management_unhealthy"),
            (("channel", "host_key_fp"), "SHA256:" + "B" * 43, "lifecycle.host_key_mismatch"),
            (("identity", "vm_id"), fx.OTHER_ID, "lifecycle.identity_mismatch"),
            (("id",), fx.OTHER_ID, "lifecycle.id_changed"),
            (("channel", "kind"), "serial", "lifecycle.missing_evidence"))
        for path, value, code in cases:
            with self.subTest(path=path):
                rec = recheck(self.ch)
                node = rec
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                self.denied(authorize(self.ready, self.ch, fresh(self.ch, check=rec)), code)
        rec = recheck(self.ch)
        rec["after"]["probes"] = rec["after"]["probes"][:1]
        self.denied(authorize(self.ready, self.ch, fresh(self.ch, check=rec)), "isolation.family_missing")

    def test_no_payload_boolean_is_an_oracle(self):
        for name, build in (("owner", owner_read), ("check", recheck)):
            for flag in ("authenticated", "fresh", "persisted", "verified", "consumed"):
                with self.subTest(record=name, flag=flag):
                    ev = fresh(self.ch, **{name: build(self.ch, **{flag: True})})
                    self.denied(authorize(self.ready, self.ch, ev), "lifecycle.unexpected_field")
        b = dict(self.ready["basis"], authenticated=True)
        self.denied(authorize(dict(self.ready, basis=b), self.ch), "lifecycle.missing_evidence")

    def test_odd_values_never_authorize(self):
        ev = fresh(self.ch)
        targets = {"challenge": self.ch, "owner_read": ev["owner_read"], "recheck": ev["recheck"],
                   "owner_read_stamp": ev["owner_read_stamp"], "recheck_stamp": ev["recheck_stamp"],
                   "stamp": ev["stamp"]}

        def leaves(node, path=()):
            if type(node) is dict:
                for k, v in node.items():
                    yield path + (k,)
                    yield from leaves(v, path + (k,))
            elif type(node) is list:
                for i, v in enumerate(node):
                    yield path + (i,)
                    yield from leaves(v, path + (i,))
        tried = 0
        for name, doc in targets.items():
            for path in list(leaves(doc)):
                for value in ODD:
                    case = copy.deepcopy(targets)
                    node = case[name]
                    for key in path[:-1]:
                        node = node[key]
                    if own.same(node[path[-1]], value):
                        continue
                    node[path[-1]] = value
                    r = own.authorize(self.ready, case["challenge"], case["owner_read"],
                                      case["owner_read_stamp"], case["recheck"],
                                      case["recheck_stamp"], case["stamp"], trust())
                    tried += 1
                    self.assertEqual(r["status"], "BLOCKED", (name, path, value))
        self.assertGreater(tried, 700)

    def test_summaries_carry_no_identifier_digest_or_path(self):
        marks = ("obs-mark-7c1e", "ctl-mark-91aa", "ch-mark-3f0d")
        t = trust(instance=marks[1], observer=marks[0])
        ready = prepared()
        world, outs = drive([{"kind": "challenge", "challenge_id": marks[2], "stamp": stamp(0)},
                             lambda w, o: fresh(o[-1]["challenge"], owner=owner_read(
                                 o[-1]["challenge"], observer=marks[0]), check=recheck(
                                 o[-1]["challenge"], observer=marks[0])),
                             {"kind": "consume", "stamp": stamp(4)}, {"kind": "lost", "stamp": stamp(9)}],
                            ready=ready, t=t)
        self.assertEqual(requests(outs), 1)
        self.assertIn(marks[2], json.dumps(outs[1]))                 # released to the observer only
        for out in outs:
            s = json.dumps(own.summarize(out))
            for secret in marks + (fx.VM_ID, fx.NONCE, fx.HOST_KEY, "/run/", "/ro/", "vm0a-a0001"):
                self.assertNotIn(secret, s)
            self.assertIsNone(re.search(r"[0-9a-f]{64}", s))
        s = own.summarize({"status": "ALLOW", "phase": "READY\n", "reasons": ["free text", "bound.plan_missing"],
                           "next_actions": [{"verb": "DELETE", "id": fx.VM_ID}], "ownership": {"status": "X"}})
        self.assertEqual((s["phase"], s["ownership"], s["reasons"], s["next_actions"], s["destructive_actions"]),
                         ("REDACTED", "REDACTED", ["bound.plan_missing"], ["REDACTED"], 1))


class Static(unittest.TestCase):
    def test_module_is_pure_and_separate(self):
        tree = ast.parse((ROOT / "lab/vm0/ownership.py").read_text())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module)
        self.assertEqual(imported, {"copy", "json", "lab.vm0", "lab.vm0.pair", "lab.vm0.reasons",
                                    "lab.vm0.strict"})
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        for banned in ("open", "exec", "eval", "compile", "__import__", "input", "print", "globals"):
            self.assertNotIn(banned, names)
        for banned in ("system", "popen", "run", "remove", "unlink", "rmtree", "write", "connect",
                       "sleep", "time", "urandom", "token_hex"):
            self.assertNotIn(banned, attrs)
        self.assertFalse([n for n in ast.walk(tree) if isinstance(n, (ast.Global, ast.Nonlocal))])
        for path in sorted((ROOT / "lab/vm0").glob("*.py")):     # nothing reviewed depends on it
            if path.name == "ownership.py":
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    self.assertNotIn("lab.vm0.ownership", [a.name for a in node.names], path.name)
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotEqual(node.module, "lab.vm0.ownership", path.name)
                    self.assertNotIn("ownership", [a.name for a in node.names], path.name)


if __name__ == "__main__":
    unittest.main()
