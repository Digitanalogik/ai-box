"""VM root: content-free gateway decisions of one run directory's audit log (argv[1])."""
import json, sys

KEEP = ("decision", "deny_reason", "http.status", "upstream_dispatched", "gen_ai.request.model")
rows = []
for line in open(sys.argv[1]):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if e.get("decision") is not None:
        rows.append({k: e.get(k) for k in KEEP if e.get(k) is not None})
print(json.dumps(rows))
