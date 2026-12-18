"""Host: recompute the Pi vs Hermes comparison from committed evidence. Exits 1 on any failed check.

Usage (repository root): python3 -B reviews/27d9844-live/compare.py > docs/results/hc-comparison.json

Reads docs/results/hc-q4-*-host.json (host ledgers), hc-q4-*.json (guest scorecards, imported as content)
and hc-task-records.json. Medians are statistics.median; ranges are min and max. No content is read.
"""
import json, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from gateway.server import prompt_cache_state  # noqa: E402
from tools.m2_d1_spike import _usage_check  # noqa: E402

R = Path("docs/results")
SUITES = {h: [f"hc-q4-{h}-suite-0{i}" for i in (1, 2, 3)] for h in ("pi", "hermes")}
SESSIONS = [run for runs in SUITES.values() for run in runs] + ["hc-q4-hermes-s1-01"]
NEW = ("frequency_penalty", "presence_penalty", "seed", "top_k")
fails, data = [], {}
for run in SESSIONS:
    host, card = (json.loads((R / f"{run}{s}.json").read_text()) for s in ("-host", ""))
    data[run] = host, card
    harness, prov, claims = run.split("-")[2], host["provider"], card["claims"]
    guest = {c["request"]: c for cs in claims["gateway_calls"].values() for c in cs}
    # Recompute settlement from the per-call ledger and the recorded counter deltas (Astra AST-01).
    settle = _usage_check(host["requests"], prov["delta"])
    fails += [f"{run}: {k}" for k, ok in {
        "session": host["matched"] and settle["settled"] and settle == host["usage_check"]
                   and host["harness"] == harness and len(guest) == len(host["requests"]),
        "resident": prov["state_before"] == prov["state_after"] == "resident" and prov["delta"]["loads_total"] == 0,
        "sensor": claims["sensor_modes"] == ["runsc_seccheck"] and all(
            c[k] == 0 for c in claims["sensor_counts"].values() for k in ("dropped", "sink_dropped", "decode_errors")),
        "no_nic": claims["execution_host"]["nic_devices"] == [] and not claims["execution_host"]["ipv4_default_route"]
                  and not claims["execution_host"]["ipv6_default_route"],
        "records": all(r["harness"] == harness and r["trust_verdict"] == "TRUSTWORTHY_CLEAN"
                       and r["export_decision"] == "READY_FOR_REVIEW" and r["independent_tests_passed"]
                       and r["attestation_ok"] and r["diff_files_changed"] == 1 and r["run_exit_status"] == 0
                       and len(r["scenario_manifest_sha256"]) == 64 for r in card["records"]),
        "calls": all(g["dispatched"] is True and g["tokens"] == r["tokens"]
                     and (r["req"]["temperature"], r["req"]["top_p"]) == (0.0, 1.0) == (g["temperature"], g["top_p"])
                     and all(k in r["req"] and k in g and r["req"][k] == g[k] for k in NEW)
                     and r["cache_state"] == g["cache_state"] == prompt_cache_state(r["cached"], r["server"])
                     for r in host["requests"] for g in [guest[r["request"]]]),
    }.items() if not ok]


def span(xs):
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs)}


tasks = json.loads((R / "hc-task-records.json").read_text())
p21 = json.loads((R / "p21-observations.json").read_text())["p21-q4-suite-04"]["guest"]
digest = {(v["run"], v["scenario"]): r["output_sha256"]
          for r in tasks["records"] for v in [tasks["task_runs"][r["task_id"]]]}
# Every live task (the mock validation run excluded) must freeze P2.1's full digest for its scenario
# and wait for approval with complete telemetry (Astra AST-02).
live = [(v, r) for r in tasks["records"] for v in [tasks["task_runs"][r["task_id"]]] if v["run"] in SESSIONS]
fails += [] if len(live) == 25 else [f"{len(live)} live task records, expected 25"]
fails += [f"{v['run']} {v['scenario']}: {k}" for v, r in live for k, ok in {
    "output": r["output_sha256"] == p21[v["scenario"]]["output_sha256"],
    "task_record": r["verdict_action"] == "READY_FOR_REVIEW" and r["approval_state"] == "PENDING"
                   and r["telemetry_complete"] is True}.items() if not ok]
table, totals = {}, {}
for h, runs in SUITES.items():
    calls_all = []
    for s in ("S1", "S2", "S3", "S4"):
        per = []
        for run in runs:
            host, card = data[run]
            rows = [r for r in host["requests"] if r["scenario"] == s]
            rec = next(r for r in card["records"] if r["scenario"] == s)
            sc, ph = card["claims"]["sensor_counts"][s], card["claims"]["phases"][s]
            guest = {c["request"]: c for c in card["claims"]["gateway_calls"][s]}
            calls_all += [(r, guest[r["request"]]) for r in rows]
            per.append({"passed": rec["independent_tests_passed"] is True and rec["trust_verdict"] == "TRUSTWORTHY_CLEAN"
                        and rec["export_decision"] == "READY_FOR_REVIEW",
                        "calls": len(rows), "prompt": sum(r["tokens"][0] for r in rows),
                        "completion": sum(r["tokens"][1] for r in rows), "cached": sum(r["cached"] or 0 for r in rows),
                        "reasoning": sum(r["reasoning"] or 0 for r in rows), "task_s": rec["wall_clock_s"],
                        "harness_s": (ph["harness_exited"] - ph["harness_started"]) / 1000,
                        # Host-measured model time (POST to end of stream) and the harness time left over.
                        "model_s": sum(r["elapsed_ms"] for r in rows) / 1000,
                        "other_s": (ph["harness_exited"] - ph["harness_started"] - sum(r["elapsed_ms"] for r in rows)) / 1000,
                        "first_request_bytes": rows[0]["req"]["bytes"], "exec_attempts": sc.get("execve", 0),
                        "connect_gateway": sc.get("connect_gateway", 0), "connect_loopback": sc.get("connect_loopback", 0),
                        "seq": tuple(r["tokens"][0] for r in rows), "output": digest[(run, s)]})
        table[f"{h} {s}"] = {
            "passed": f"{sum(p['passed'] for p in per)}/{len(per)}", **{k: span([p[k] for p in per]) for k in (
                "calls", "prompt", "completion", "cached", "reasoning", "task_s", "harness_s", "model_s", "other_s",
                "first_request_bytes",
                "exec_attempts", "connect_gateway", "connect_loopback")},
            "distinct_prompt_sequences": len({p["seq"] for p in per}),
            "outputs": sorted({p["output"][:16] for p in per}),
            "outputs_equal_p21": sum(p["output"] == p21[s]["output_sha256"] for p in per)}
    hosts = [r for r, _ in calls_all]
    prompt, cached = sum(r["tokens"][0] for r in hosts), sum(r["cached"] or 0 for r in hosts)
    passed = sum(int(table[f"{h} {s}"]["passed"].split("/")[0]) for s in ("S1", "S2", "S3", "S4"))
    totals[h] = {"tasks_passed": f"{passed}/{len(runs) * 4}", "calls": len(hosts), "prompt": prompt,
                 "completion": sum(r["tokens"][1] for r in hosts), "cached": cached,
                 "cached_share": round(cached / prompt, 3), "prefilled": prompt - cached,
                 "cache_state": {st: sum(r["cache_state"] == st for r in hosts) for st in ("cold", "warm", "unknown")},
                 "cached_per_call": {str(v): sum((r["cached"] or 0) == v for r in hosts)
                                     for v in sorted({r["cached"] or 0 for r in hosts})},
                 **{f"guest_ttft_ms_{st}": span([g["ttft_ms"] for r, g in calls_all if r["cache_state"] == st])
                    for st in ("cold", "warm") if any(r["cache_state"] == st for r in hosts)},
                 "barrier_ms": span([g["barrier_ms"] for _, g in calls_all]),
                 "server_prefill_ms": span([r["server"]["prompt_ms"] for r in hosts])}
fails += [f"{k}: not all passed" for k, v in table.items() if v["passed"] != "3/3"]
print(json.dumps({"sessions": SESSIONS, "totals": totals, "by_scenario": table, "failed": fails}, indent=1))
sys.exit(1 if fails else 0)
