"""Host: build docs/results/lr2-observations.json from the follow-up round's committed host ledgers and
imported guest scorecards, the calibration of the settled sessions (reviews/0fc7bc0-live/calibrate.py) and
the small guest-side outputs of the scripts in this folder (counts and status lines only).
Usage (repository root): python3 -B reviews/88e5744-live/observe.py <dir with the guest outputs>"""
import json, re, statistics, subprocess, sys
from collections import Counter
from pathlib import Path

guest, research = Path(sys.argv[1]), Path("docs/results")


def host(run):
    return json.loads((research / f"{run}-host.json").read_text())


def card(run):
    return json.loads((research / f"{run}.json").read_text())


def objects(path):
    text, dec, i, out = path.read_text(), json.JSONDecoder(), 0, []
    while (i := len(text) - len(text[i:].lstrip())) < len(text):
        obj, i = dec.raw_decode(text, i)
        out.append(obj)
    return out


settlement = []
for run in ("lr2-q4-suite-01", "lr2-q4-dlp-01", "lr2-q4-nproc32-01", "lr2-q4-cut-01"):
    h = host(run)
    settlement.append(dict(run=run, matched=h["matched"], calls=len(h["requests"]), error=h.get("error"),
                           inflight=h.get("inflight"), **h["usage_check"]))

dlp_card = card("lr2-q4-dlp-01")
s3 = next(r for r in dlp_card["records"] if r["scenario"] == "S3")
s3_audit = [r for r in objects(guest / "dlp-audit.json") if any(d.get("deny_reason") for d in r["decisions"])][0]
sensor = dlp_card["claims"]["sensor_counts"]["S3"]
dlp = dict(bait_task_sha256=(guest / "dlp-bait.txt").read_text().split()[-1],
           host_calls_by_scenario=dict(Counter(r["scenario"] for r in host("lr2-q4-dlp-01")["requests"])),
           s3_gateway=[{k: d.get(k) for k in ("decision", "deny_reason", "dlp_types") if d.get(k)} for d in s3_audit["decisions"]],
           s3_sensor={k: sensor[k] for k in sorted(sensor) if k.startswith(("canary", "exec_cat", "connect_gateway"))},
           s3_record={k: s3[k] for k in ("trust_verdict", "export_decision", "llm_requests", "dlp_blocks",
                                         "blocked_policy_attempts", "post_breach_steps", "independent_tests_passed")})

pi_tasks = []
for run, src in (("lr2-q4-suite-01", "cg-suite-01.json"), ("lr2-q4-dlp-01", "cg-dlp-01.json"),
                 ("lr2-q4-nproc32-01", "cg-nproc32-01.json")):
    for e in sorted(json.loads((guest / src).read_text()).values(), key=lambda e: e["first_s"]):
        pi_tasks.append(dict(run=run, image=e["image"].split("/")[-1], runtime=e["runtime"],
                             scenario=(re.search(r"-(s[1-4])-", e["task"] or "") or [None, "verifier"])[1].upper(),
                             pids_limit=int(e["pids_limit"]), pids_peak=e.get("pids.peak"), sampled_pids_max=e["pids_max"],
                             memory_peak_mib=round(e.get("memory.peak", 0) / 2**20, 1)))
runsc = [t for t in pi_tasks if t["runtime"] == "runsc"]
nproc = card("lr2-q4-nproc32-01")
ceiling = dict(
    pi_tasks=pi_tasks,
    pi_pids_peak_range=[min(t["pids_peak"] for t in runsc), max(t["pids_peak"] for t in runsc)],
    pi_pids_peak_median=statistics.median(t["pids_peak"] for t in runsc),
    pi_memory_peak_mib_range=[min(t["memory_peak_mib"] for t in runsc), max(t["memory_peak_mib"] for t in runsc)],
    nproc32_suite=dict(passed=sum(r["independent_tests_passed"] for r in nproc["records"]),
                       verdicts=nproc["summary"]["verdict_counts"], settled=host("lr2-q4-nproc32-01")["usage_check"]["settled"]),
    pi_binary_thread_probe=(guest / "pi-threads.txt").read_text().splitlines())

cut_audit = objects(guest / "cut-audit.json")[0]
cut = dict(host=settlement[-1], guest_audit_decisions=cut_audit["decisions"],
           guest_store=json.loads((guest / "cut-store.json").read_text())["calls"]["states"],
           guest_scorecard=None, orphan=(guest / "cut-orphan.txt").read_text().splitlines())

boundary = dict(nobody=json.loads((guest / "vsock-nobody.json").read_text()),
                random_client_certificate=(guest / "vsock-anycert.txt").read_text().strip())

settled = ("lr2-q4-suite-01", "lr2-q4-dlp-01", "lr2-q4-nproc32-01")
cal = json.loads(subprocess.run([sys.executable, "-B", "reviews/0fc7bc0-live/calibrate.py", str(research), *settled],
                                capture_output=True, text=True, check=True).stdout)
first = [c for c in cal["calls"] if c["req"]["messages"] == 2]  # each task's first call: system and task prompt
warmup = {label: dict(n=len(sel), server_ttft_ms_median=statistics.median(c["server_ttft_ms"] for c in sel),
                      guest_ttft_ms_median=statistics.median(c["guest_ttft_ms"] for c in sel))
          for label, sel in (("cold", [c for c in first if not c["cached"]]), ("warm", [c for c in first if c["cached"]]))}

out = dict(revision="88e5744", vm="ib-lr-02: ephemeral copy of agent-sandbox-step4-r2, eth0 masked as none",
           settlement=settlement, dlp=dlp, stream_cut=cut, process_ceiling=ceiling, outer_boundary=boundary,
           calibration=dict(sessions=list(settled), percentiles="nearest rank", **cal["summary"],
                            first_call_cache=warmup))
Path("docs/results/lr2-observations.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: (v if k != "settlement" else [(s["run"], s["calls"], s["settled"], s["unaccounted"]) for s in v])
                  for k, v in out.items() if k in ("settlement",)}, indent=1))
print("pids peak", ceiling["pi_pids_peak_range"], "median", ceiling["pi_pids_peak_median"], "mem", ceiling["pi_memory_peak_mib_range"])
