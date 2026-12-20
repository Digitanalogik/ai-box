from dataclasses import replace
import json
import unittest

from controller.review import Candidate, Review, Vote
from gateway.contract import normalize, catalog
from observe.decision import READY, HOLD, Result
from observe.events import Binding, uid
from tools.runsc_preflight import NEED, inspect


class ReviewModel(unittest.TestCase):
    def setUp(self):
        self.ready = Result(READY, (), False)
        self.hold = Result(HOLD, ("AS-090",), True)
        b = Binding(uid(), 1, "1"*64, "2"*64, "3"*64, "simulation", "4"*64)
        self.c = Candidate(b, "5"*64, "6"*64, "7"*64)
        self.r = Review(self.c, self.ready)

    def test_ready_never_approves(self):
        self.assertFalse(self.r.consume_once(self.c, self.ready))

    def test_rejected_is_terminal(self):
        self.r.record(Vote.REJECT)
        self.assertFalse(self.r.consume_once(self.c, self.ready))
        with self.assertRaises(ValueError):
            self.r.record(Vote.APPROVE)

    def test_exactly_once_local_model(self):
        self.r.record(Vote.APPROVE)
        self.assertTrue(self.r.consume_once(self.c, self.ready))
        self.assertFalse(self.r.consume_once(self.c, self.ready))

    def test_hold_invalidates_approval(self):
        self.r.record(Vote.APPROVE)
        self.assertFalse(self.r.consume_once(self.c, self.hold))
        self.assertFalse(self.r.consume_once(self.c, self.ready))

    def test_no_review_for_unverified_output(self):
        with self.assertRaises(ValueError):
            Review(self.c, self.hold)

    def test_digest_or_binding_change_requires_new_review(self):
        altered = [replace(self.c, **{k:"b"*64}) for k in ("artifact","tests","evidence")]
        altered += [replace(self.c, binding=replace(self.c.binding, **{k:v}))
                    for k,v in (("attempt",2),("policy_digest","8"*64),("run_id",uid()))]
        for c in altered:
            r = Review(self.c,self.ready)
            r.record(Vote.APPROVE)
            self.assertFalse(r.consume_once(c,self.ready))
            self.assertFalse(r.consume_once(self.c,self.ready))


class Wire(unittest.TestCase):
    def encode(self, **kw):
        raw = dict(model="coder", messages=[dict(role="user",content="Example")])
        return json.dumps(raw | kw).encode()

    def test_max_tokens_default(self):
        self.assertEqual(normalize(self.encode())["max_tokens"],4096)

    def test_client_can_reduce_cap(self):
        self.assertEqual(normalize(self.encode(max_tokens=10))["max_tokens"],10)

    def test_invalid_budget(self):
        for cap in (True, 0, 4097, -1, 1.0, None):
            with self.assertRaises(ValueError):
                normalize(self.encode(max_tokens=cap))

    def test_forbidden_fields(self):
        for field in ("base_url","headers","provider","stream","user","run_id","unknown"):
            with self.assertRaises(ValueError):
                normalize(self.encode(**{field:False}))

    def test_duplicate_or_invalid(self):
        for raw in (b'{"model":"coder","model":"coder","messages":[]}', b'{"a":NaN}',
                    b"X"*32769, b"\xff", self.encode(model="cloud"),self.encode(messages=[])):
            with self.assertRaises(ValueError):
                normalize(raw)

    def test_known_local_tools_only(self):
        self.assertEqual(normalize(self.encode(tools=catalog()))["tools"], catalog())
        for tools in ([{"type":"function"}], [], None):
            with self.assertRaises(ValueError):
                normalize(self.encode(tools=tools))


class Metadata(unittest.TestCase):
    def test_unknown_format_blocked(self):
        self.assertTrue(inspect(""))

    def test_fixture_distinguishes_point_and_field(self):
        lines = ["Name: remote"] + [
            f"Name: {k}, optional fields: [], context fields: [{'|'.join(NEED['context'])}]"
            for k in NEED["points"]]
        text = "\n".join(lines)
        self.assertEqual(inspect(text), {})
        self.assertIn("sink", inspect("\n".join(lines[1:])))
        self.assertTrue(inspect(text.replace("|thread_id","")))
        self.assertTrue(inspect("\n".join(lines[:-1])))
