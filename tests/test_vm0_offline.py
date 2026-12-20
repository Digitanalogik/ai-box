"""Synthetic gVisor frames only. No listener or VM is needed."""
import json
import unittest
from lab.vm0.evidence import assessment, profile, classify_pair, compare_metadata, cut_consistent
from lab.vm0.wire import HEADER, MAX_FRAME, decode_frame

CID = "a"*64


def varint(value):
    value &= (1 << 64) - 1
    data = bytearray()
    while value >= 128:
        data.append((value & 127) | 128)
        value >>= 7
    return bytes(data) + bytes([value])


def field(key, value):
    if type(value) is int:
        return varint(8*key) + varint(value)
    return varint(8*key+2) + varint(len(value)) + value


def fixture(denied=True):
    ctx = field(1, 1000) + field(2, 1) + field(3, 99) + field(6, CID.encode())
    start = field(1, ctx) + field(2, CID.encode()) + field(4, b"private-argv-marker")
    frames = [decode_frame(HEADER.pack(8, 1, 0) + start)]
    def operation(kind, number, descriptor, result, flags=0, errno=0):
        op = field(3, number) + field(4, descriptor)
        if kind == 7:
            op += field(6, b"/ro/canary") + field(7, flags)
        for suffix in (b"", field(2, field(1, result)+field(2, errno))):
            frames.append(decode_frame(HEADER.pack(8, kind, 0)+field(1, ctx)+suffix+op))
    def marker():
        operation(7, 257, -100, 3)
        operation(8, 3, 3, 0)
    marker()
    if denied:
        operation(7, 257, -100, -1, 1, 30)
    marker()
    return frames


def cut():
    def drain():
        c = dict(conn=1, frames=11, closed_utc=None, first_dropped=0, last_dropped=0,
                 max_dropped=0, dropped_decreases=0, invalid=0, truncated=0)
        return dict(ok=True, read=0, eof=False, frames_total=11, conns=[c])
    return dict(rc=dict(pause=0,list=0,resume=0),
                trace=dict(parsed=True,sessions=1,name="Default",dropped=0,
                           sinks=[dict(name="remote",dropped=0)]),drain1=drain(),drain2=drain())


class Offline(unittest.TestCase):
    def test_denial_and_markers_are_only_observations(self):
        for denied, expected in [(True, "EROFS_OBSERVED"), (False, "IDLE_PATTERN_ONLY")]:
            frames = fixture(denied)
            barrier = cut()
            for item in ("drain1", "drain2"):
                barrier[item]["frames_total"] = barrier[item]["conns"][0]["frames"] = len(frames)
            result = assessment(frames, "amd64", CID, barrier)
            self.assertTrue(result["cut_consistent"])
            self.assertFalse(assessment(frames[:-1], "amd64", CID, barrier)["cut_consistent"])
            self.assertEqual(result["observation"], expected)
            self.assertFalse(result["advance"] or result["release_enabled"] or result["runtime_verified"])
            self.assertEqual(result["completeness"], "UNPROVEN")
            self.assertNotIn("private-argv-marker", json.dumps(frames))
            self.assertNotIn("raw_b64", json.dumps(frames))

    def test_bad_windows(self):
        f = fixture()
        cases = [[], None, f[:-1], f[:6]+f[7:], f[:5]+[f[6],f[5]]+f[7:]]
        for key, value in (("flags", 0), ("sysno", 56), ("pathname", "/other")):
            item = fixture()
            item[6][2][key] = value
            cases.append(item)
        for key,value in (("thread_start_time_ns", 4), ("container_id", "x"), ("thread_id", None)):
            item = fixture()
            item[6][2]["context_data"][key] = value
            cases.append(item)
        late = fixture()
        late[7][0]["dropped"] = 1
        cases.append(late)
        for bad in cases:
            self.assertEqual(classify_pair(bad, "amd64", CID), "INCONCLUSIVE")

    def test_cut_uncertainty(self):
        self.assertTrue(cut_consistent(cut()))
        self.assertFalse(cut_consistent({}))
        for key, updates in [("trace", dict(sessions=0)), ("trace", dict(name="other")),
                             ("rc", dict(resume=False)), ("drain2", dict(ok=False)),
                             ("drain2", dict(eof=True)), ("drain2", dict(read=1))]:
            item = cut()
            item[key].update(updates)
            self.assertFalse(cut_consistent(item))
        changed = cut()
        changed["drain2"]["frames_total"] = changed["drain2"]["conns"][0]["frames"] = 12
        self.assertFalse(cut_consistent(changed))
        loss = cut()
        loss["trace"]["dropped"] = loss["trace"]["sinks"][0]["dropped"] = 7
        for drain in ("drain1","drain2"):
            loss[drain]["conns"][0]["last_dropped"] = 7
        self.assertFalse(cut_consistent(loss))

    def test_malformed_wire_fails_closed(self):
        for data in (b"", HEADER.pack(8,1,0), HEADER.pack(8,77,0)+b"X", b"x"*(MAX_FRAME+1),
                     HEADER.pack(8,7,0)+field(3,257)*2, HEADER.pack(8,7,0)+b"\x18"+b"\xff"*10):
            self.assertIsNotNone(decode_frame(data)[-1])

    def test_arch_profiles(self):
        for arch,number in [("amd64",77), ("arm64",46)]:
            p = profile(arch)
            self.assertIn(f"syscall/sysno/{number}/exit", p)
            lines = [f"POINTS ({len(p)})"] + [
                f"Name: {k}, optional fields: [{'|'.join(o)}], context fields: [{'|'.join(c)}]"
                for k, (o, c) in p.items()] + ["", "SINKS (1)", "Name: remote"]
            text = "\n".join(lines)
            self.assertEqual(compare_metadata(text, arch), {})
            self.assertTrue(compare_metadata(text.replace("fd_path", ""), arch))
        with self.assertRaises(ValueError):
            profile("other")

    def test_denial_requires_consistent_exit_and_frame_order(self):
        for result, verdict in [(0, "EROFS_OBSERVED"), (-1, "EROFS_OBSERVED"),
                                (7, "INCONCLUSIVE"), (True, "INCONCLUSIVE")]:
            f = fixture()
            f[6][2]["exit"]["result"] = result
            self.assertEqual(classify_pair(f, "amd64", CID), verdict)
        for obj, key, value in [(0, "type", 34), (2, "exit", {"result": 5})]:
            f = fixture()
            f[5][obj][key] = value
            self.assertEqual(classify_pair(f, "amd64", CID), "INCONCLUSIVE")
        f = fixture()
        f[0][2]["context_data"]["time_ns"] += 1
        self.assertEqual(classify_pair(f, "amd64", CID), "INCONCLUSIVE")
