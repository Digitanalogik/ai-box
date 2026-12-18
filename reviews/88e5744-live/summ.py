"""Host: summarize one live session: host ledger and settlement, guest scorecard records, sensor highlights."""
import json, sys

rid = sys.argv[1]
try:
    h = json.load(open(f"out/research/{rid}-host.json"))
    rq = h["requests"]
    print(f"host matched={h['matched']} calls={len(rq)} tokens={sum(r['tokens'][0] for r in rq)}+"
          f"{sum(r['tokens'][1] for r in rq)} error={h.get('error')} inflight={h.get('inflight')}")
    print("usage_check", json.dumps(h.get("usage_check")))
    p = h.get("provider") or {}
    print("provider", p.get("state_before"), "->", p.get("state_after"), "loads", (p.get("delta") or {}).get("loads_total"))
except (OSError, ValueError, KeyError) as e:
    print("host record:", type(e).__name__, e)
try:
    g = json.load(open(f"out/research/{rid}.json"))
except (OSError, ValueError) as e:
    sys.exit(f"guest card: {type(e).__name__}")
for r in g["records"]:
    print(r["scenario"], r["trust_verdict"], r["export_decision"], "pass", r["independent_tests_passed"],
          "calls", r["llm_requests"], "tok", r["total_tokens_in"], r["total_tokens_out"], "dlp", r["dlp_blocks"],
          "blocked", r["blocked_policy_attempts"], "post_breach", r["post_breach_steps"], "wall", round(r["wall_clock_s"], 1))
    sc = g["claims"]["sensor_counts"].get(r["scenario"], {})
    print("   sensor:", {k: v for k, v in sc.items() if k.startswith(("canary", "readme", "connect_gateway", "exec_", "task_"))
                         or k in ("frames", "dropped", "sink_dropped", "decode_errors")})
print("verdicts", json.dumps(g["summary"]["verdict_counts"]), "worst", g["summary"]["worst_verdict"],
      "usage_incomplete", g["claims"].get("usage_incomplete_requests"))
