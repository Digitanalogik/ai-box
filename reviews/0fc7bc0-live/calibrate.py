"""Join host and guest records per model call and decompose usage and latency.

Usage: python3 -B reviews/0fc7bc0-live/calibrate.py RESULTS_DIR RUN_ID... > observations.json

RESULTS_DIR holds <run>-host.json (host client output) and <run>.json (guest scorecard,
imported as content). Durations come from each endpoint's own monotonic clock; no
cross-host timestamps are compared. Output contains no prompts or completions.
"""
import json, statistics, sys
from pathlib import Path


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return round(xs[min(len(xs) - 1, round(q * (len(xs) - 1)))], 3) if xs else None


def stats(xs):
    xs = [x for x in xs if x is not None]
    return {"n": len(xs), "p50": pct(xs, 0.5), "p95": pct(xs, 0.95), "min": pct(xs, 0), "max": pct(xs, 1)} if xs else None


def join(results, run):
    host = json.loads((results / f"{run}-host.json").read_text())
    card = json.loads((results / f"{run}.json").read_text())
    guest = {c["request"]: (s, c) for s, calls in card["claims"]["gateway_calls"].items() for c in calls}
    rows = []
    for h in host["requests"]:
        scenario, g = guest[h["request"]]
        srv, up = h["server"] or {}, g["upstream"] or {}
        rows.append({
            "run": run, "scenario": scenario, "request": h["request"],
            # Parsed fields, not bytes: both sides decode the same stream with gateway.server.provider_details.
            "tokens_match": g["tokens"] == h["tokens"], "relay_fields_match": up == srv and g["finish"] == h["finish"],
            "tokens_in": h["tokens"][0], "tokens_out": h["tokens"][1], "reasoning": h["reasoning"],
            "cached": h["cached"], "finish": h["finish"], "tool_turn": h["finish"] == ["tool_calls"],
            "req": h["req"], "server_ttft_ms": srv.get("ttft_ms"), "prefill_ms": srv.get("prompt_ms"),
            "decode_ms": srv.get("predicted_ms"), "server_total_ms": srv.get("total_ms"),
            "prefill_tok_s": round(srv["prompt_n"] / srv["prompt_ms"] * 1000, 1) if srv.get("prompt_ms") else None,
            "decode_tok_s": round(srv["predicted_n"] / srv["predicted_ms"] * 1000, 1) if srv.get("predicted_ms") else None,
            "draft_accept": round(srv["draft_n_accepted"] / srv["draft_n"], 3) if srv.get("draft_n") else None,
            "kv_reused": srv.get("cache_n"), "host_ttft_ms": h["ttft_ms"], "host_headers_ms": h["headers_ms"],
            "host_elapsed_ms": h["elapsed_ms"], "guest_ttft_ms": g["ttft_ms"], "barrier_ms": g["barrier_ms"],
            "guest_latency_ms": g["latency_ms"],
            # Offsets between adjacent observers of the same call (each on its own clock).
            "host_minus_server_ttft_ms": round(h["ttft_ms"] - srv["ttft_ms"], 3) if h["ttft_ms"] is not None and srv.get("ttft_ms") else None,
            "relay_ttft_ms": round(g["ttft_ms"] - g["barrier_ms"] - h["ttft_ms"], 3)
            if None not in (g["ttft_ms"], g["barrier_ms"], h["ttft_ms"]) else None,
            "relay_total_ms": round(g["latency_ms"] - g["barrier_ms"] - h["elapsed_ms"], 3)
            if None not in (g["latency_ms"], g["barrier_ms"]) else None,
        })
    phases = card["claims"].get("phases") or {}
    return host, card, rows, phases


def main(argv):
    results, runs = Path(argv[0]), argv[1:]
    calls, phase_rows, sessions = [], [], {}
    for run in runs:
        host, card, rows, phases = join(results, run)
        calls += rows
        sessions[run] = {"matched": host["matched"], "host_posts": len(host["requests"]), "provider": host["provider"],
                         "gpu": {k: host[k] for k in ("gpu_samples", "gpu_busy_mean_pct", "gpu_busy_peak_pct", "vram_peak_bytes")},
                         "execution_host": card["claims"].get("execution_host"),
                         "verified_passes": card["summary"]["verified_passes"], "scenarios": len(card["records"])}
        for scenario, p in phases.items():
            if "key_issued" in p:
                phase_rows.append({"run": run, "scenario": scenario, "witness_ms": p["witness_read"] - p["container_started"],
                                   "freeze_ms": p["frozen"] - p["witness_read"], "check_ms": p["attested"] - p["frozen"],
                                   "start_to_key_ms": p["key_issued"] - p["container_started"],
                                   "harness_ms": p["harness_exited"] - p["harness_started"],
                                   "verify_ms": p["verified"] - p["packed"], "run_ms": p["verified"]})
    tool = [c for c in calls if c["tool_turn"]]
    text = [c for c in calls if not c["tool_turn"]]
    summary = {
        "calls": len(calls), "tokens_match": all(c["tokens_match"] for c in calls),
        "relay_fields_match": all(c["relay_fields_match"] for c in calls),
        "tokens_in": sum(c["tokens_in"] for c in calls), "tokens_out": sum(c["tokens_out"] for c in calls),
        "reasoning_tokens": sum(c["reasoning"] or 0 for c in calls), "cached_tokens": sum(c["cached"] or 0 for c in calls),
        "kv_reused_tokens": sum(c["kv_reused"] or 0 for c in calls),
        "finish": {f: sum(c["finish"] == [f] for c in calls) for f in sorted({x for c in calls for x in c["finish"] or []})},
        "request_temperature_values": sorted({str(c["req"]["temperature"]) for c in calls}),
        "request_top_p_values": sorted({str(c["req"]["top_p"]) for c in calls}),
        "max_tokens_values": sorted({c["req"]["max_tokens"] for c in calls}),
        **{k: stats([c[k] for c in calls]) for k in ("server_ttft_ms", "prefill_tok_s", "decode_tok_s", "draft_accept",
                                                       "host_headers_ms", "barrier_ms", "relay_ttft_ms", "relay_total_ms",
                                                       "guest_ttft_ms", "host_elapsed_ms")},
        "host_minus_server_ttft_ms_tool_turns": stats([c["host_minus_server_ttft_ms"] for c in tool]),
        "host_minus_server_ttft_ms_text_turns": stats([c["host_minus_server_ttft_ms"] for c in text]),
        "runsc_phases": {k: stats([r[k] for r in phase_rows]) for k in ("witness_ms", "freeze_ms", "check_ms",
                                                                         "start_to_key_ms", "harness_ms", "verify_ms", "run_ms")},
    }
    json.dump({"summary": summary, "sessions": sessions, "phases": phase_rows, "calls": calls},
              sys.stdout, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
