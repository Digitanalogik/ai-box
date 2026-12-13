"""Before and after: the 2e5c258 counterexamples against the VM-0a model.

"Before" values are read from reviews/2e5c258/*.json, which record what the
original vm0-kit did with command doubles and synthetic evidence. "After"
values are computed here, in memory, from the corresponding synthetic
scenario. A row passes when the after result meets the W02 requirement.
"""
from pathlib import Path

from controller.policy import parse
from lab.vm0 import cuts, distribution, doubles, fixtures, lifecycle, pair, startup, summary
from lab.vm0.wire import HEADER

ROOT = Path(__file__).resolve().parents[2]
BEFORE = ROOT / "reviews" / "2e5c258"
MAX_INPUT = 65536
CUT_EXPECT = {"runtime_id": fixtures.CASES["idle"]["cid"], "session": "Default", "conn": 1, "epoch": 1}


def load(name):
    raw = (BEFORE / name).read_bytes()
    if len(raw) > MAX_INPUT:
        raise ValueError("before evidence over its bound")
    return parse(raw)


def _no_name_after_failure(host):
    """After the first PRESERVE request nothing may target a name."""
    seen_fail = False
    for call in host.calls:
        if call["verb"] == "PRESERVE":
            seen_fail = True
        if seen_fail and "name" in call:
            return False
    return True


def _lifecycle_row(result, host, stage, reason):
    ok = (result["status"] == "BLOCKED" and result["blocked_at"] == stage
          and reason in result["reasons"] and result["destructive_actions"] == 0
          and result["preserved"] and _no_name_after_failure(host)
          and host.calls[-1]["verb"] == "PRESERVE"
          and not any(c["verb"] == "RUN_CASE" for c in host.calls)
          and not result["recommend_vm1"])
    after = (f"BLOCKED at {result['blocked_at']} ({reason}); requests "
             f"{'/'.join(c['verb'] for c in host.calls)}; destructive 0; preserved")
    return ok, after


def _case_with(name, raw):
    obs, _ = fixtures.case(name, 7, raw)
    expect = {"version_text": fixtures.VERSION_TEXT,
              "sentry_sha256": fixtures.sha("gvisor-bin/gvisor_sentry")}
    return pair.check_case(obs, raw, expect)


def _cut_with(edit):
    c = fixtures.cut(9, 1)
    edit(c)
    return cuts.check_cut(c, CUT_EXPECT)


def rows():
    host_mocks = load("host-mocks.json")
    evidence = load("vm-evidence.json")
    prof = load("vm-profile.json")
    out = []

    def row(rid, source, before, ok, after):
        out.append({"id": rid, "counterexample": source, "before": before, "after": after,
                    "pass": bool(ok)})

    # Host-side lifecycle ---------------------------------------------------
    hm = host_mocks["mp_collision"]
    res, host, _ = doubles.drive(create="collision")
    row("H1", "host-mocks mp_collision", f"rc {hm['rc']}, delete requested {hm['delete_requested']}",
        *_lifecycle_row(res, host, "created", "lifecycle.launch_collision"))
    hm = host_mocks["lv_uncertain"]
    other = {"vm0a-a0001": {"id": fixtures.OTHER_ID, "owner": "0" * 64}}

    def uncertain(obs):
        obs["lookup"].update(result="error", code="connection_failed")
    res, host, _ = doubles.drive({"absent": uncertain}, existing=other)
    ok, after = _lifecycle_row(res, host, "absent", "lifecycle.lookup_unknown")
    row("H2", "host-mocks lv_uncertain", f"rc {hm['rc']}, delete requested {hm['delete_requested']}",
        ok and host.vms == other, after + "; the other VM is untouched")
    for rid, key in (("H3", "mp_probe255"), ("H4", "lv_probe255")):
        hm = host_mocks[key]

        def transport(obs):
            for p in obs["after"]["probes"]:
                p["transport_rc"] = 255
        res, host, _ = doubles.drive({"isolation": transport})
        ok, after = _lifecycle_row(res, host, "isolation", "isolation.transport_error")
        row(rid, f"host-mocks {key}", f"rc {hm['rc']}, run started {hm['started_run']}, "
            f"declared blocked {hm['declared_blocked']}, delete requested {hm['delete_requested']}",
            ok and fixtures.VM_ID in {v['id'] for v in host.vms.values()}, after)

    # Analysis verdicts ------------------------------------------------------
    for rid, key in (("E1", "empty"), ("E2", "failed_preflight"), ("E3", "simulation")):
        ev = evidence[key]
        if key == "empty":
            a, raw = fixtures.attempt(observations=[], preserve=False)
            res = lifecycle.validate(a, raw)
            ok = res["setup"] == "MISSING" and res["collection"] == "NOT_STARTED"
        elif key == "failed_preflight":
            def bad_meta(obs):
                obs["metadata_text"] = fixtures.metadata_text(drop="syscall/openat/exit")
            res, _, _ = doubles.drive({"preflight": bad_meta})
            ok = res["blocked_at"] == "preflight" and res["setup"] == "BLOCKED"
        else:
            a, raw = fixtures.attempt()
            res = lifecycle.validate(a, raw)
            ok = res["status"] == "COMPLETE_PENDING_REVIEW" and res["label"] == "SIMULATED"
        s = summary.summarize(res)
        ok = ok and not s["recommend_vm1"] and not s["advance"] and s["decision_hint"] != "VM-1"
        row(rid, f"vm-evidence {key}", f"rc {ev['rc']}, hint '{ev['hint'][:40]}'",
            ok, f"{res['status']}; setup {res['setup']}, collection {res['collection']}; "
            f"hint {s['decision_hint']}; recommend_vm1 false")

    def control(rid, key, obs, want):
        res = startup.check_negative_control(obs)
        row(rid, f"vm-evidence {key}", str(evidence[key]),
            res["status"] == want[0] and want[1] in res["reasons"],
            f"{res['status']} ({', '.join(res['reasons'])})")
    base = {"control": "missing_listener", "create": {"rc": 1, "cause": "sink_connect_refused"},
            "trace_list": {"parsed": True, "sessions": []}, "start_issued": False,
            "state_after": {"exists": False, "status": "absent"}, "frames_total": 0, "warnings": []}
    control("E4", "missing_create_result", dict(base, create={"cause": None}),
            ("INCONCLUSIVE", "control.missing_result"))
    control("E5", "wrong_error_cause", dict(base, create={"rc": 2, "cause": "wrong_cli_option"}),
            ("FAILED", "control.wrong_cause"))

    def cutrow(rid, key, edit, want, reason):
        res = _cut_with(edit)
        ev = evidence[key]
        row(rid, f"vm-evidence {key}", f"status {ev['status']}",
            res["status"] == want and reason in res["reasons"],
            f"{res['status']} ({', '.join(res['reasons'])})")

    def equal_drops(c):
        c["actions"][2]["trace"]["sessions"][0]["sinks"][0]["dropped"] = 7
        for i in (1, 3):
            c["actions"][i]["result"]["conns"][0]["last_dropped"] = 7
    cutrow("E6", "equal_positive_counters", equal_drops, "LOSSY", "cut.lossy")
    cutrow("E7", "failed_drain", lambda c: c["actions"][3].update(result={"ok": False, "read": 0,
           "eof": False, "frames_total": 9, "conns": []}), "INVALID", "cut.drain_failed")

    def late_frame(c):
        d = c["actions"][3]["result"]
        d["frames_total"] = d["conns"][0]["frames"] = 10
        d["read"] = 1
    cutrow("E8", "async_frame_between_drains", late_frame, "ASYNC", "cut.async_between_drains")

    def no_rc(c):
        for a in c["actions"]:
            a.pop("rc")
        c["actions"][2]["trace"] = {"parsed": True, "sessions": []}
    cutrow("E9", "absent_rc_and_session", no_rc, "INVALID", "cut.missing_evidence")

    # Pattern and identity ---------------------------------------------------
    cid = fixtures.CASES["idle"]["cid"]
    orphan = fixtures.canary_frames("idle")
    orphan.insert(5, fixtures.syscall(7, cid, 257, -100, "enter", flags=1, time_ns=2045))
    res = _case_with("idle", orphan)
    row("E10", "vm-evidence orphan_enter_as_idle", evidence["orphan_enter_as_idle"],
        res["observation"] != "IDLE_PATTERN_ONLY" and "pair.unpaired_enter" in res["reasons"],
        f"{res['observation']} ({', '.join(res['reasons'])})")
    broken = fixtures.canary_frames("idle")
    broken.insert(5, b"incomplete")
    res = _case_with("idle", broken)
    row("E11", "vm-evidence invalid_line_and_orphan_as_idle",
        evidence["invalid_line_and_orphan_as_idle"],
        res["observation"] == "INVALID" and "pair.invalid_frame" in res["reasons"],
        f"{res['observation']} ({', '.join(res['reasons'])})")
    eid = fixtures.CASES["erofs"]["cid"]
    frames = fixtures.canary_frames("erofs")
    bare = fixtures.field(2, fixtures.field(1, -1) + fixtures.field(2, 30)) + fixtures.field(3, 257) \
        + fixtures.field(4, -100) + fixtures.field(6, b"/ro/canary") + fixtures.field(7, 1)
    frames[6] = HEADER.pack(8, 7, 0) + bare
    res = _case_with("erofs", frames)
    row("E12", "vm-evidence missing_identity_erofs", evidence["missing_identity_erofs"],
        res["observation"] == "INVALID" and "pair.missing_source_identity" in res["reasons"],
        f"{res['observation']} ({', '.join(res['reasons'])})")
    frames = fixtures.canary_frames("erofs")
    frames[6] = fixtures.syscall(7, "f" * 64, 257, -100, "exit", -1, 30, flags=1, time_ns=2050)
    res = _case_with("erofs", frames)
    row("E13", "vm-evidence different_containers_paired", str(evidence["different_containers_paired"]),
        res["observation"] == "INVALID" and "pair.wrong_container" in res["reasons"],
        f"{res['observation']} ({', '.join(res['reasons'])})")
    obs, raw = fixtures.case("erofs", 7)
    obs["hashes"].pop("after")
    del raw[-2:]
    obs["window"] = fixtures.window(raw, obs["window"]["ref"])
    obs["cut"] = fixtures.cut(len(raw), 2)
    res = pair.check_case(obs, raw, {"version_text": fixtures.VERSION_TEXT,
                                     "sentry_sha256": fixtures.sha("gvisor-bin/gvisor_sentry")})
    row("E14", "vm-evidence read_only_without_close_or_after_hash",
        evidence["read_only_without_close_or_after_hash"],
        not res["valid"] and {"pair.hash_missing", "pair.missing_marker"} <= set(res["reasons"]),
        f"{res['observation']} ({', '.join(res['reasons'])})")

    # Cuts and series ---------------------------------------------------------
    empty = fixtures.cut(0, 1)
    res = cuts.check_cut(empty, CUT_EXPECT)
    row("E15", "vm-evidence step11_no_frames_no_execution_proof",
        evidence["step11_no_frames_no_execution_proof"],
        res["status"] == "EMPTY", f"{res['status']}; induced-loss series deferred")
    for rid, key, make in (("E16", "step12_no_frames", lambda i: fixtures.cut(0, 1, 100 + 100 * i)),
                           ("E17", "step12_loss_after_last", None)):
        series = []
        for i in range(100):
            if make:
                series.append(make(i))
            else:
                c = fixtures.cut(10 * (i + 1), 1, 100 + 100 * i)
                c["actions"][2]["trace"]["sessions"][0]["sinks"][0]["dropped"] = 4
                series.append(c)
        res = cuts.check_series(series, CUT_EXPECT, 100)
        ev = evidence[key]
        row(rid, f"vm-evidence {key}", f"{ev['verdict']}: {ev['detail'][:28]}",
            res["status"] == "FAILED" and "series.not_clean" in res["reasons"],
            f"{res['status']} {res['counts']}")

    # Redaction ---------------------------------------------------------------
    marker = b"SYNTHETIC-ARGV-MARKER"
    base_obs, base_raw = fixtures.stages()
    raw = fixtures.canary_frames("erofs", args=(b"/canary", marker))
    base_raw["a0001-erofs"] = raw
    for o in base_obs:
        if o.get("case") == "erofs":
            o["window"] = fixtures.window(raw, o["window"]["ref"])
    a, _ = fixtures.attempt(observations=base_obs)
    text = str(summary.summarize(lifecycle.validate(a, base_raw)))
    ev = evidence["raw_argv"]
    row("E18", "vm-evidence raw_argv", f"argv digest {ev['decoded_sha']}, path in raw base64 "
        f"{ev['canary_path_in_base64']}", marker.decode() not in text and "canary" not in text,
        "summary carries no argument, path, digest or raw byte")

    # Distribution and profile -------------------------------------------------
    m = fixtures.manifest()
    m["members"] = [x for x in m["members"] if x["path"] == "runsc"]
    appr = fixtures.approval()
    appr["members"] = [x for x in appr["members"] if x["path"] == "runsc"]
    res = distribution.compare(appr, m)
    ev = evidence["tree_only_runsc"]
    row("E19", "vm-evidence tree_only_runsc", f"rc {ev['rc']}, ok {ev['tool']['ok']}",
        not res["ok"] and "distribution.role_missing" in res["reasons"]
        and not distribution.invocation_allowed(res, "version"),
        f"REJECT ({', '.join(res['reasons'])}); no invocation")
    m = fixtures.manifest()
    m["members"][1]["type"] = "fifo"
    res = distribution.compare(fixtures.approval(), m)
    ev = evidence["tree_nonregular"]
    row("E20", "vm-evidence tree_nonregular", f"rc {ev['rc']}, ok {ev['tool']['ok']}",
        not res["ok"] and "distribution.irregular_member" in res["reasons"],
        f"REJECT ({', '.join(res['reasons'])})")
    a, raw = fixtures.attempt()
    res = lifecycle.validate(a, raw)
    row("P1", "vm-profile named_ftruncate", f"raw {prof['amd64']['raw']}, named "
        f"{prof['amd64']['named_ftruncate']}",
        res["preflight"]["metadata"] == "MATCH" and res["preflight"]["named_ftruncate"] == "UNMET",
        "raw 11-point profile MATCH; named ftruncate UNMET; no ftruncate test claimed")
    row("P2", "vm-profile release_mirror_files", f"{len(prof['release_mirror_files'])} files, "
        "one publisher", res["preflight"]["trust_origins"] == 1,
        f"trust origins {res['preflight']['trust_origins']}; two channels are one origin")
    return out


def markdown(table):
    lines = ["| ID | Counterexample | Before (2e5c258) | After (VM-0a) | Pass |",
             "|---|---|---|---|---|"]
    for r in table:
        cells = [r["id"], r["counterexample"], str(r["before"]), r["after"], "yes" if r["pass"] else "NO"]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    return "\n".join(lines)
