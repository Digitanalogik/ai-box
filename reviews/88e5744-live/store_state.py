"""VM root: call states in the newest run's gateway budget store (no content): table names, per-state counts."""
import glob, json, os, sqlite3
db = max(glob.glob("/root/p21/out/benchmark-state/run-*/runs/*/control/gateway.db"), key=os.path.getmtime)
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
out = {"tables": tables}
for t in tables:
    cols = [r[1] for r in con.execute(f"pragma table_info({t})")]
    if "state" in cols:
        out[t] = {"columns": cols, "states": dict(con.execute(f"select state, count(*) from {t} group by state").fetchall())}
print(json.dumps(out, indent=1))
