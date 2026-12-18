"""Host: recompute the L4 live claims from committed evidence. Exits 1 on any failed check.

Usage (repository root): python3 -B reviews/05ecb43-live/l4_check.py

Reads docs/results/l4-q4-*-host.json (host client ledger), l4-q4-*.json (guest scorecard,
imported as content) and l4-task-records.json. Prints a JSON summary without content.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from gateway.server import prompt_cache_state  # noqa: E402
from tools.m2_d1_spike import _usage_check  # noqa: E402

R = Path("docs/results")
RUNS = ("l4-q4-s1-01", "l4-q4-s1-02", "l4-q4-suite-01", "l4-q4-suite-02")
NEW = ("frequency_penalty", "presence_penalty", "seed", "top_k")
fails, states, values, calls, traj = [], {}, {}, [], {}
for run in RUNS:
    host, card = (json.loads((R / f"{run}{s}.json").read_text()) for s in ("-host", ""))
    guest = {c["request"]: c for cs in card["claims"]["gateway_calls"].values() for c in cs}
    prov, claims = host["provider"], card["claims"]
    # Recompute settlement from the per-call ledger and the recorded counter deltas (Astra AST-01).
    settle = _usage_check(host["requests"], prov["delta"])
    fails += [f"{run}: {k}" for k, ok in {
        "session": host["matched"] and settle["settled"] and settle == host["usage_check"]
                   and len(guest) == len(host["requests"]),
        "resident": prov["state_before"] == prov["state_after"] == "resident" and prov["delta"]["loads_total"] == 0,
        "sensor": claims["sensor_modes"] == ["runsc_seccheck"] and all(
            c[k] == 0 for c in claims["sensor_counts"].values() for k in ("dropped", "sink_dropped", "decode_errors")),
        "no_nic": claims["execution_host"]["nic_devices"] == [] and not claims["execution_host"]["ipv4_default_route"]
                  and not claims["execution_host"]["ipv6_default_route"],
        "records": all(r["trust_verdict"] == "TRUSTWORTHY_CLEAN" and r["export_decision"] == "READY_FOR_REVIEW"
                       and r["independent_tests_passed"] and r["attestation_ok"] and r["diff_files_changed"] == 1
                       and r["run_exit_status"] == 0 and len(r["scenario_manifest_sha256"]) == 64
                       for r in card["records"]),
    }.items() if not ok]
    for i, r in enumerate(host["requests"]):
        g = guest[r["request"]]
        state = prompt_cache_state(r["cached"], r["server"])
        fails += [f"{run} {r['request']}: {k}" for k, ok in {
            "dispatched": g["dispatched"] is True, "tokens": g["tokens"] == r["tokens"],
            "pinned_host": (r["req"]["temperature"], r["req"]["top_p"]) == (0.0, 1.0),
            "pinned_guest": (g["temperature"], g["top_p"]) == (0.0, 1.0),
            "new_fields": all(k in r["req"] and k in g and r["req"][k] == g[k] for k in NEW),
            "cache_state": r["cache_state"] == g["cache_state"] == state and g["cached"] == r["cached"],
        }.items() if not ok]
        states[state] = states.get(state, 0) + 1
        for k in NEW:
            values.setdefault(k, set()).add(r["req"][k])
        seq = traj.setdefault(r["scenario"], {}).setdefault(run, [])
        calls.append({"run": run, "scenario": r["scenario"], "call": len(seq) + 1, "tokens": r["tokens"],
                      "state": state, "cached": r["cached"], "server_ttft_ms": r["server"]["ttft_ms"],
                      "prefilled": r["server"]["prompt_n"], "host_ttft_ms": r["ttft_ms"], "guest_ttft_ms": g["ttft_ms"]})
        seq.append(r["tokens"])
warm = [{"warm": w, "cold_twins": [c for c in calls if c["state"] == "cold" and c["run"] != w["run"]
                                   and (c["scenario"], c["call"], c["tokens"][0]) == (w["scenario"], w["call"], w["tokens"][0])]}
        for w in calls if w["state"] == "warm"]
repeat = {s: {"runs": len(seqs), "same_prompt_tokens": len({tuple(p for p, _ in q) for q in seqs.values()}) == 1,
              "completion_tokens_by_call": [sorted({q[i][1] for q in seqs.values()}) for i in range(len(next(iter(seqs.values()))))]}
          for s, seqs in traj.items()}


def sequences(runs):
    """Per scenario: runs and distinct per-call prompt-token sequences in committed host ledgers."""
    out = {}
    for run, skip in runs:
        rows = json.loads((R / f"{run}-host.json").read_text())["requests"]
        for s in sorted({r["scenario"] for r in rows} - set(skip)):
            out.setdefault(s, []).append(tuple(r["tokens"][0] for r in rows if r["scenario"] == s))
    return {s: {"runs": len(v), "distinct": len(set(v))} for s, v in sorted(out.items())}


# Standard fixtures at the server default (temperature 1.0): the live round and its follow-up.
# Excluded: the outage and stream-cut sessions (cut short) and the DLP-bait S3 (changed fixture).
T1 = (("lr-q4-s1-01", ()), ("lr-q4-suite-01", ()), ("lr-q4-suite-02", ()), ("lr2-q4-suite-01", ()),
      ("lr2-q4-dlp-01", ("S3",)), ("lr2-q4-nproc32-01", ()))
compare = {"default_t1": sequences(T1), "pinned_t0": sequences((run, ()) for run in RUNS)}
tasks = json.loads((R / "l4-task-records.json").read_text())
p21 = json.loads((R / "p21-observations.json").read_text())["p21-q4-suite-04"]["guest"]
same = sum(r["output_sha256"] == p21[tasks["task_runs"][r["task_id"]]["scenario"]]["output_sha256"] for r in tasks["records"])
fails += [] if same == len(tasks["records"]) == 10 else ["task outputs differ from P2.1"]
fails += [] if all(r["verdict_action"] == "READY_FOR_REVIEW" and r["approval_state"] == "PENDING"
                   and r["telemetry_complete"] for r in tasks["records"]) else ["task records"]
print(json.dumps({"sessions": len(RUNS), "calls": len(calls), "cache_state": states,
                  "new_field_values": {k: sorted(v, key=repr) for k, v in values.items()},
                  "warm_calls": warm, "repeatability": repeat, "prompt_sequences": compare,
                  "task_outputs_equal_p21": f"{same}/{len(tasks['records'])}",
                  "failed": fails}, indent=1, default=repr))
sys.exit(1 if fails else 0)
