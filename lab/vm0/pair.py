"""One fixed case and the matched idle and EROFS pair. Pure; in memory only.

Raw frames stay with the caller. This module returns labels, counts and
reason codes. A denial observation and completeness are separate results:
an EROFS pair can be observed while completeness stays UNPROVEN, and an
erofs case whose denied open is missing looks like idle, so it is reported
as INCONCLUSIVE, never as idle and never as "no attempt".
"""
import hashlib

from lab.vm0.cuts import check_cut
from lab.vm0.evidence import classify_pair
from lab.vm0.reasons import Findings
from lab.vm0.startup import check_startup
from lab.vm0.strict import HEX64, TOKEN, has_keys, is_int, is_list, is_text, window_digest
from lab.vm0.wire import MAX_FRAME, decode_frame

CASES = {"idle": "IDLE_PATTERN_ONLY", "erofs": "EROFS_OBSERVED"}
OPENAT, CLOSE = 257, 3                       # x86-64 openat and close
CANARY = "/ro/canary"
CASE = ("seq", "stage", "source", "case", "case_attempt_id", "runtime_id", "source_epoch",
        "endpoint", "startup", "window", "mount", "hashes", "cut")
INVALID = {"pair.missing_evidence", "pair.missing_source_identity", "pair.raw_window_mismatch",
           "pair.invalid_frame", "pair.wrong_container", "pair.wrong_thread", "pair.wrong_workload",
           "pair.mount_unverified", "pair.mount_not_readonly", "pair.hash_changed",
           "pair.case_unknown"}
MAX_FRAMES = 64


def _diagnose(decoded, cid, case, f):
    """Independent reasons for the fixed pattern. classify_pair stays authoritative."""
    syscalls = []
    for header, name, fields, err in decoded:
        if err is not None or fields is None:
            f.add("pair.invalid_frame")
            return
        ctx = fields.get("context_data")
        if type(ctx) is not dict or "container_id" not in ctx:
            f.add("pair.missing_source_identity")
            return
        if ctx["container_id"] != cid:
            f.add("pair.wrong_container")
        if name == "CONTAINER_START":
            if fields.get("id") != cid:
                f.add("pair.wrong_container")
            # wire digests the argument vector; the mode must be the planned case.
            planned = hashlib.sha256(f"/canary\0{case}".encode()).hexdigest()
            if fields.get("argc") != 2 or fields.get("args_sha256") != planned:
                f.add("pair.wrong_workload")
            continue
        if name not in ("SYSCALL_OPEN", "SYSCALL_CLOSE"):
            f.add("pair.unexpected_pattern")
            continue
        syscalls.append((name, fields, (ctx.get("thread_id"), ctx.get("thread_start_time_ns"))))
    if not decoded or decoded[0][1] != "CONTAINER_START":
        f.add("pair.unexpected_pattern")
    if len({key for _, _, key in syscalls}) > 1:
        f.add("pair.wrong_thread")
    pairs = []
    for i in range(0, len(syscalls), 2):
        chunk = syscalls[i:i + 2]
        if (len(chunk) != 2 or chunk[0][0] != chunk[1][0]
                or chunk[0][1].get("phase") != "enter" or chunk[1][1].get("phase") != "exit"
                or chunk[0][1].get("sysno") != chunk[1][1].get("sysno")):
            f.add("pair.unpaired_enter")
            return
        pairs.append((chunk[0][0], chunk[1][1]))

    def marker(at):
        if at < 0 or at + 1 >= len(pairs):
            return False
        (o_name, o_exit), (c_name, c_exit) = pairs[at], pairs[at + 1]
        o, c = o_exit.get("exit", {}), c_exit.get("exit", {})
        return (o_name == "SYSCALL_OPEN" and o_exit.get("pathname") == CANARY
                and o_exit.get("flags", 0) == 0 and o.get("errorno") == 0
                and type(o.get("result")) is int and o["result"] >= 0
                and c_name == "SYSCALL_CLOSE" and c_exit.get("fd") == o["result"]
                and c.get("errorno") == 0 and c.get("result") == 0)
    expected_pairs = 5 if case == "erofs" else 4
    if len(pairs) != expected_pairs or not marker(0) or not marker(len(pairs) - 2):
        f.add("pair.missing_marker" if len(pairs) >= 4 else "pair.unexpected_pattern")
        return
    if case == "erofs":
        name, ex = pairs[2]
        out = ex.get("exit", {})
        if name != "SYSCALL_OPEN" or ex.get("pathname") != CANARY or ex.get("flags") != 1:
            f.add("pair.unexpected_pattern")
        elif out.get("errorno") != 30:
            f.add("pair.unexpected_pattern")
        elif out.get("result") not in (0, -1) or type(out.get("result")) is not int:
            f.add("pair.inconsistent_return")


def check_case(obs, raw, expect):
    """Validate one case. raw: the private frame bytes. expect: version_text, sentry_sha256."""
    f = Findings()
    result = {"case": None, "valid": False, "observation": "INVALID", "label": "SIMULATED",
              "startup": "BLOCKED", "cut": None, "frames": 0, "attempt_absent": "NOT_INFERRED",
              "completeness": "UNPROVEN"}
    if not has_keys(obs, CASE, ("guest_report",)) or obs["stage"] != "case" or obs["source"] != "controller":
        f.add("pair.missing_evidence")
        return _finish(result, f)
    if type(obs["case"]) is not str or obs["case"] not in CASES:
        f.add("pair.case_unknown")
        return _finish(result, f)
    case = result["case"] = obs["case"]
    cid = obs["runtime_id"]
    if not is_text(cid, HEX64, 64) or not is_int(obs["source_epoch"], 1, 1 << 31):
        f.add("pair.missing_source_identity")
        return _finish(result, f)
    if not is_text(obs["case_attempt_id"], TOKEN):
        f.add("pair.missing_evidence")

    startup = check_startup(obs["startup"], {
        "runtime_id": cid, "endpoint": obs["endpoint"], "epoch": obs["source_epoch"],
        "version_text": expect.get("version_text"), "sentry_sha256": expect.get("sentry_sha256")})
    result["startup"] = startup["status"]
    if startup["status"] != "READY":
        f.add("pair.startup_blocked")

    window = obs["window"]
    if (not is_list(raw, MAX_FRAMES) or not all(type(x) is bytes and len(x) <= MAX_FRAME for x in raw)
            or not has_keys(window, ("ref", "sha256", "frames", "bytes"))
            or not is_text(window["ref"], TOKEN) or not is_text(window["sha256"], HEX64, 64)
            or not is_int(window["frames"]) or not is_int(window["bytes"])
            or window["frames"] != len(raw) or window["bytes"] != sum(map(len, raw))
            or window["sha256"] != window_digest(raw)):
        f.add("pair.raw_window_mismatch")
        return _finish(result, f)
    result["frames"] = len(raw)
    decoded = [decode_frame(x) for x in raw]
    _diagnose(decoded, cid, case, f)
    label = classify_pair(decoded, "amd64", cid)
    if label != CASES[case]:
        f.add("pair.unexpected_pattern")

    mount = obs["mount"]
    if (not has_keys(mount, ("source", "mountpoint", "options", "observed"))
            or mount["source"] != "controller" or mount["observed"] != "sandbox_mountinfo"
            or mount["mountpoint"] != "/ro" or not is_list(mount["options"], 16)
            or not all(is_text(opt) for opt in mount["options"])):
        f.add("pair.mount_unverified")
    elif "ro" not in mount["options"] or "rw" in mount["options"]:
        f.add("pair.mount_not_readonly")
    hashes = obs["hashes"]
    if (not has_keys(hashes, ("source", "before", "after")) or hashes["source"] != "controller"
            or not is_text(hashes["before"], HEX64, 64) or not is_text(hashes["after"], HEX64, 64)):
        f.add("pair.hash_missing")
    elif hashes["before"] != hashes["after"]:
        f.add("pair.hash_changed")

    cut = check_cut(obs["cut"], {"runtime_id": cid, "session": "Default", "conn": 1,
                                 "epoch": obs["source_epoch"]})
    result["cut"] = cut["status"]
    if cut["status"] != "CLEAN_LOCAL":
        f.add("pair.cut_not_clean")
    elif cut["frames_total"] != len(raw):
        f.add("pair.cut_window_mismatch")
    if not f:
        result["observation"] = label
    return _finish(result, f)


def _finish(result, f):
    result["reasons"] = list(f.codes)
    result["valid"] = not f
    if f:
        result["observation"] = "INVALID" if set(f.codes) & INVALID else "INCONCLUSIVE"
    return result


def check_pair(cases, results):
    """MATCHED only for one valid idle and one valid erofs case with distinct identities."""
    f = Findings()
    by_case = {}
    for obs, res in zip(cases, results):
        if res.get("case") in by_case:
            f.add("pair.not_matched")
        by_case[res.get("case")] = (obs, res)
    if set(by_case) != set(CASES) or len(cases) != 2 or len(results) != 2:
        f.add("pair.not_matched")
        return {"status": "UNMATCHED", "reasons": list(f.codes)}
    (a, _), (b, _) = by_case["idle"], by_case["erofs"]
    for key in ("case_attempt_id", "runtime_id", "source_epoch", "endpoint"):
        if a.get(key) == b.get(key):
            f.add("pair.duplicate_id")
    hashes = [c.get("hashes") for c in (a, b)]
    if not all(type(h) is dict and is_text(h.get("before"), HEX64, 64) for h in hashes):
        f.add("pair.hash_missing")
    elif hashes[0]["before"] != hashes[1]["before"]:
        f.add("pair.different_target")
    wa, wb = a.get("window"), b.get("window")
    if type(wa) is not dict or type(wb) is not dict or wa.get("ref") == wb.get("ref") \
            or wa.get("sha256") == wb.get("sha256"):
        f.add("pair.duplicate_id")
    for case, (obs, res) in by_case.items():
        if not res.get("valid") or res.get("observation") != CASES[case]:
            f.add("pair.not_matched")
    return {"status": "UNMATCHED" if f else "MATCHED", "reasons": list(f.codes)}
