"""Pause, list, drain and resume as evidence about one observation boundary.

A clean cut is a local consistency result only. Zero counters cannot prove
that the source emitted everything (no source sequence number or final
acknowledgement exists in this sink format), so completeness stays UNPROVEN.
"""
from lab.vm0.reasons import Findings
from lab.vm0.strict import MAX_INT, has_keys, is_int, is_list

ORDER = ("pause", "drain", "list", "drain", "resume")
CONN = ("conn", "epoch", "frames", "first_dropped", "last_dropped", "max_dropped",
        "dropped_decreases", "invalid", "truncated", "closed")
DROP_KEYS = ("first_dropped", "last_dropped", "max_dropped")
INVALID = {"cut.missing_evidence", "cut.order", "cut.action_failed", "cut.session_changed",
           "cut.drain_failed", "cut.connection_closed", "cut.no_connection",
           "cut.extra_connection", "cut.connection_changed", "cut.counter_decrease",
           "cut.malformed_frames"}


def _drain(result, expect, f):
    """Return frames_total for one drain or None after recording why."""
    if not has_keys(result, ("ok", "read", "eof", "frames_total", "conns")):
        f.add("cut.missing_evidence")
        return None
    if result["ok"] is not True:
        f.add("cut.drain_failed")
        return None
    if result["eof"] is not False:
        f.add("cut.connection_closed")
    conns = result["conns"]
    if not is_list(conns, 8) or not is_int(result["read"]) or not is_int(result["frames_total"]):
        f.add("cut.missing_evidence")
        return None
    if not conns:
        f.add("cut.no_connection")
        return None
    if len(conns) > 1:
        f.add("cut.extra_connection")
    c = conns[0]
    if not has_keys(c, CONN) or not all(is_int(c[k]) for k in CONN if k != "closed"):
        f.add("cut.missing_evidence")
        return None
    if c["conn"] != expect.get("conn") or c["epoch"] != expect.get("epoch"):
        f.add("cut.connection_changed")
    if c["closed"] is not False:
        f.add("cut.connection_closed")
    if c["frames"] != result["frames_total"] or result["read"] > result["frames_total"]:
        f.add("cut.missing_evidence")
    if any(c[k] for k in DROP_KEYS):
        f.add("cut.lossy")
    if c["dropped_decreases"]:
        f.add("cut.counter_decrease")
    if c["invalid"] or c["truncated"]:
        f.add("cut.malformed_frames")
    return result["frames_total"]


def check_cut(cut, expect, previous_total=0):
    """Classify one cut. expect: runtime_id, session name, conn and epoch from startup.

    previous_total is the cumulative frame count before this cut. A cut must
    add frames; an unchanged or lower total is EMPTY or a decrease.
    """
    f = Findings()
    total = None
    if (not has_keys(cut, ("source", "actions", "receiver")) or cut["source"] != "controller"
            or not is_list(cut["actions"], 8)):
        f.add("cut.missing_evidence")
        return _verdict(f, None)
    actions = cut["actions"]
    ops = [a.get("op") if type(a) is dict else None for a in actions]
    if tuple(ops) != ORDER:
        f.add("cut.order")
        return _verdict(f, None)
    last = 0
    for a in actions:
        if not is_int(a.get("t_ns"), 1) or a["t_ns"] <= last:
            f.add("cut.order")
        else:
            last = a["t_ns"]
        if "rc" not in a or type(a["rc"]) is not int:
            f.add("cut.missing_evidence")
        elif a["rc"] != 0:
            f.add("cut.action_failed")
    keys = {"pause": ("op", "rc", "t_ns", "id"), "resume": ("op", "rc", "t_ns", "id"),
            "list": ("op", "rc", "t_ns", "id", "trace"), "drain": ("op", "rc", "t_ns", "result")}
    if not all(has_keys(a, keys[a["op"]]) for a in actions):
        f.add("cut.missing_evidence")
        return _verdict(f, None)
    if any(a["id"] != expect.get("runtime_id") for a in actions if "id" in a):
        f.add("cut.session_changed")              # pause, list and resume hit one sandbox
    trace = actions[2]["trace"]
    parsed = type(trace) is dict and trace.get("parsed") is True
    sessions = trace.get("sessions") if parsed else None
    if not parsed or not is_list(sessions, 8):
        f.add("cut.missing_evidence")
    elif (len(sessions) != 1 or type(sessions[0]) is not dict
          or sessions[0].get("name") != expect.get("session")
          or not is_list(sessions[0].get("sinks"), 8) or len(sessions[0]["sinks"]) != 1
          or type(sessions[0]["sinks"][0]) is not dict
          or sessions[0]["sinks"][0].get("name") != "remote"):
        f.add("cut.session_changed")
    else:
        dropped = sessions[0]["sinks"][0].get("dropped")
        if not is_int(dropped):
            f.add("cut.missing_evidence")
        elif dropped:
            f.add("cut.lossy")
    first = _drain(actions[1]["result"], expect, f)
    second = _drain(actions[3]["result"], expect, f)
    if first is not None and second is not None:
        if second < first:
            f.add("cut.counter_decrease")
        elif second > first or actions[3]["result"]["read"]:
            f.add("cut.async_between_drains")
        total = second
        if not is_int(previous_total, 0, MAX_INT) or first < previous_total:
            f.add("cut.counter_decrease")
        elif first == previous_total:
            f.add("cut.empty")
    rx = cut["receiver"]
    rx_keys = ("events_after_pause", "connections_seen", "invalid_total", "truncated_total")
    if not has_keys(rx, rx_keys) or not all(is_int(rx[k]) for k in rx_keys):
        f.add("cut.missing_evidence")
    else:
        if rx["events_after_pause"]:
            f.add("cut.async_between_drains")
        if rx["connections_seen"] != 1:
            f.add("cut.extra_connection" if rx["connections_seen"] > 1 else "cut.no_connection")
        if rx["invalid_total"] or rx["truncated_total"]:
            f.add("cut.malformed_frames")
    return _verdict(f, total)


def _verdict(f, total):
    codes = set(f.codes)
    if codes & INVALID:
        status = "INVALID"
    elif "cut.lossy" in codes:
        status = "LOSSY"
    elif "cut.async_between_drains" in codes:
        status = "ASYNC"
    elif "cut.empty" in codes:
        status = "EMPTY"
    else:
        status = "CLEAN_LOCAL"
    return {"status": status, "reasons": list(f.codes), "frames_total": total,
            "completeness": "UNPROVEN"}


def check_series(cuts, expect, required):
    """Every cut clean and adding frames on one session and connection.

    Synthetic only. The real 100-cut load series is deferred; a passing
    series here still proves nothing about completeness.
    """
    f = Findings()
    counts = {}
    if not is_list(cuts, 1000) or not is_int(required, 1, 1000):
        f.add("series.count")
        return {"status": "FAILED", "reasons": list(f.codes), "counts": counts,
                "completeness": "UNPROVEN"}
    if len(cuts) != required:
        f.add("series.count")
    previous = 0
    last_resume = None
    for cut in cuts:
        v = check_cut(cut, expect, previous)
        if v["status"] == "CLEAN_LOCAL":
            actions = cut["actions"]
            if last_resume is not None and actions[0]["t_ns"] <= last_resume:
                f.add("series.order")
            last_resume = actions[-1]["t_ns"]
        counts[v["status"]] = counts.get(v["status"], 0) + 1
        if v["status"] != "CLEAN_LOCAL":
            f.add("series.not_clean")
            if {"cut.session_changed", "cut.connection_changed"} & set(v["reasons"]):
                f.add("series.identity_changed")
        if v["frames_total"] is not None and v["frames_total"] >= previous:
            previous = v["frames_total"]
    status = "FAILED" if f else "CONSISTENT_LOCAL"
    return {"status": status, "reasons": list(f.codes), "counts": counts,
            "completeness": "UNPROVEN"}
