"""Measurement primitives only. No path from here to a trusted audit event."""
from pathlib import Path
import re

from controller.policy import parse
from tools.runsc_preflight import check_profile
from lab.vm0.wire import HEADER, TYPES

POINTS = Path(__file__).with_name("session.template.json")
# Linux openat, close, truncate and ftruncate in the pinned source tables.
NUMBERS = {"amd64": (257, 3, 76, 77), "arm64": (56, 57, 45, 46)}


def profile(arch):
    if arch not in NUMBERS:
        raise ValueError("unsupported VM-0 architecture")
    _, _, truncate, ftruncate = NUMBERS[arch]
    source = POINTS.read_text().replace("@TRUNCATE@", str(truncate))
    session = parse(source.replace("@FTRUNCATE@", str(ftruncate)))["trace_session"]
    points = session["points"]
    result = {p["name"]: (p.get("optional_fields", []), p["context_fields"]) for p in points}
    if len(result) != len(points) or len(points) != 11:
        raise ValueError("incomplete or duplicate VM-0 points")
    return result


def compare_metadata(text, arch):
    return check_profile(text, profile(arch))


def _zero(v):
    return type(v) is int and v == 0


def _positive(v):
    return type(v) is int and v > 0


def cut_consistent(cut):
    """Necessary local checks. A True result gives no proof of completeness."""
    try:
        if not all(_zero(cut["rc"][key]) for key in ("pause", "list", "resume")):
            return False
        t = cut["trace"]
        if (t["parsed"] is not True or type(t["sessions"]) is not int or t["sessions"] != 1
                or t["name"] != "Default" or not _zero(t["dropped"])
                or len(t["sinks"]) != 1 or t["sinks"][0]["name"] != "remote"
                or not _zero(t["sinks"][0]["dropped"])):
            return False
        first, second = cut["drain1"], cut["drain2"]
        for d in (first, second):
            if (d["ok"] is not True or d["eof"] is not False or len(d["conns"]) != 1
                    or not _positive(d["frames_total"]) or type(d["read"]) is not int
                    or not 0 <= d["read"] <= d["frames_total"]):
                return False
            c = d["conns"][0]
            if (not _positive(c["conn"]) or not _positive(c["frames"])
                    or c["frames"] != d["frames_total"] or c["closed_utc"] is not None
                    or not all(_zero(c[key]) for key in ("first_dropped", "last_dropped",
                               "max_dropped", "dropped_decreases", "invalid", "truncated"))):
                return False
        return (first["conns"][0]["conn"] == second["conns"][0]["conn"]
                and _zero(second["read"]) and first["frames_total"] == second["frames_total"])
    except (TypeError, KeyError, IndexError):
        return False


def classify_pair(frames, arch, cid):
    """Recognize only a known, complete canary frame pattern in a lab fixture.

    Input is a list of decode_frame tuples. cid is supplied separately. This
    cannot establish peer provenance, honest emission, or an end-of-stream.
    """
    try:
        if (type(frames) not in (list, tuple) or arch not in NUMBERS or type(cid) is not str or not re.fullmatch(r"[a-f0-9]{64}", cid)
                or len(frames) not in (9, 11)):
            return "INCONCLUSIVE"
        for h, label, _, err in frames:
            if (err is not None or not _zero(h["dropped"])
                    or h["size"] != HEADER.size or not _positive(h["type"])
                    or TYPES.get(h["type"]) != label):
                return "INCONCLUSIVE"
        _, start, fields, _ = frames[0]
        if (start != "CONTAINER_START" or fields["id"] != cid
                or fields["context_data"]["container_id"] != cid
                or not _positive(fields["context_data"]["time_ns"])):
            return "INCONCLUSIVE"
        openat, close, _, _ = NUMBERS[arch]
        tid = None
        timestamp = fields["context_data"]["time_ns"]
        for _, name, fields, _ in frames[1:]:
            ctx = fields["context_data"]
            key = (ctx["thread_id"], ctx["thread_start_time_ns"])
            if (ctx["container_id"] != cid or not all(map(_positive, key))
                    or (tid is not None and tid != key)
                    or not _positive(ctx["time_ns"]) or ctx["time_ns"] < timestamp):
                return "INCONCLUSIVE"
            tid, timestamp = key, ctx["time_ns"]
        def operation(at, number, name, mode=None, fd=None):
            begin, end = frames[at:at+2]
            for (_, typ, f, _), phase in zip((begin, end), ("enter", "exit")):
                if (typ != name or f["phase"] != phase or f["sysno"] != number
                        or ("exit" in f) != (phase == "exit")):
                    raise ValueError("operation")
                if name == "SYSCALL_OPEN":
                    if (f["pathname"] != "/ro/canary" or f.get("flags", 0) != mode
                            or f["fd"] != -100):
                        raise ValueError("target")
                elif f.get("fd", 0) != fd:
                    raise ValueError("handle")
            ex = end[2]["exit"]
            if type(ex["errorno"]) is not int or type(ex["result"]) is not int:
                raise ValueError("result")
            return ex["errorno"], ex["result"]
        def marker(i):
            errno, fd = operation(i, openat, "SYSCALL_OPEN", 0)
            return errno == 0 and fd >= 0 and operation(i+2, close, "SYSCALL_CLOSE", fd=fd) == (0, 0)
        if not marker(1) or not marker(len(frames)-4):
            return "INCONCLUSIVE"
        if len(frames) == 9:
            return "IDLE_PATTERN_ONLY"
        # openat's VFS error path returns raw rval=0 with errno, while the
        # Open proto comment describes -1. Record this as observation only.
        if operation(5, openat, "SYSCALL_OPEN", 1) in ((30, 0), (30, -1)):
            return "EROFS_OBSERVED"
    except (TypeError, KeyError, ValueError, IndexError):
        pass
    return "INCONCLUSIVE"


def assessment(frames, arch, cid, cut):
    """No VM-1 or release decision is possible with this format."""
    aligned = (isinstance(frames, (list, tuple)) and cut_consistent(cut)
               and cut["drain2"]["frames_total"] == len(frames))
    return dict(observation=classify_pair(frames, arch, cid),
                cut_consistent=aligned,
                completeness="UNPROVEN", runtime_verified=False,
                advance=False, release_enabled=False)
