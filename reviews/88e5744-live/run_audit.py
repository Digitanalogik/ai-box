"""VM root: summarize gateway decisions of the newest run(s) without content: decision, reason, status,
dispatch and usage per call, plus the files left in each run directory."""
import glob, json, os, sys

logs = sorted(glob.glob("/root/p21/out/benchmark-state/run-*/runs/*/control/gateway_audit.jsonl"), key=os.path.getmtime)
for path in logs[-int(sys.argv[1]) if len(sys.argv) > 1 else -1:]:
    run = path.split("/runs/")[1].split("/")[0]
    rows = []
    for line in open(path):
        try:
            e = json.loads(line)
        except ValueError:
            rows.append({"torn_line": len(line)})
            continue
        if e.get("decision") is None:
            continue
        rows.append({k: e.get(k) for k in ("decision", "deny_reason", "http.status", "upstream_dispatched",
                                           "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                                           "usage_incomplete", "dlp.redacted") if e.get(k) is not None}
                    | ({"dlp_types": sorted({f.get("type") for f in e["dlp.findings"]})} if e.get("dlp.findings") else {}))
    rundir = path.split("/control/")[0]
    print(json.dumps({"run": run, "decisions": rows,
                      "files": sorted(os.path.relpath(p, rundir) for p in glob.glob(rundir + "/**", recursive=True)
                                      if os.path.isfile(p))[:40]}, indent=1))
