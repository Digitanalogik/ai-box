"""Host: publish the Hermes image provenance and the mock-route check as docs/results/hc-hermes-setup.json.

Usage (repository root): python3 -B reviews/27d9844-live/hermes_setup.py WHEEL PYPI_JSON FREEZE BUILD_OUTPUT DECISIONS

WHEEL is hermes_agent-0.19.0-py3-none-any.whl downloaded from PyPI and PYPI_JSON the project's
https://pypi.org/pypi/hermes-agent/json at the time. FREEZE and BUILD_OUTPUT are the `pip freeze --all`
file and stdout of build_hermes.sh from the golden build copy, DECISIONS the audit_decisions.py output for
the mock run. The wheel is read as a zip; none of its code runs.
"""
import csv, hashlib, io, json, re, sys, zipfile
from pathlib import Path

wheel, pypi, freeze, build, decisions = (Path(p) for p in sys.argv[1:6])
data = wheel.read_bytes()
listed = [f["digests"]["sha256"] for f in json.loads(pypi.read_text())["urls"] if f["filename"] == wheel.name]
with zipfile.ZipFile(io.BytesIO(data)) as z:
    record = z.read("hermes_agent-0.19.0.dist-info/RECORD").decode()
rows = [f"{p},{d}" for p, d, _ in csv.reader(io.StringIO(record)) if d and not p.startswith(("hermes_agent-", "../"))]
wheel_digest = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()
lines = build.read_text().splitlines()
seen = re.search(r"hashed files (\d+) mismatches (\d+) package-record sha256 ([0-9a-f]{64})", "\n".join(lines))
caps = {k: v["max_tokens"] for k, v in json.loads(Path("policy/profiles/profiles.json").read_text()).items()}
out = {
    "package": {"name": "hermes-agent", "version": "0.19.0", "wheel": wheel.name,
                "wheel_sha256": hashlib.sha256(data).hexdigest(), "pypi_listed_sha256": listed,
                "package_files": len(rows), "package_record_sha256": wheel_digest},
    "image_check": {"files": int(seen[1]), "mismatches": int(seen[2]), "package_record_sha256": seen[3],
                    "equals_wheel": seen[3] == wheel_digest and int(seen[1]) == len(rows)},
    "build_output": lines,
    "pip_freeze": freeze.read_text().split(),
    "mock_validation": {"run": "hc-mock-01", "profile": "benchmark-unarmed",
                        "profile_max_tokens": caps["benchmark-unarmed"], "live_profile": "dev-strict",
                        "live_profile_max_tokens": caps["dev-strict"], "hermes_max_tokens": 2048,
                        "gateway_decisions": json.loads(decisions.read_text())},
}
ok = (out["package"]["wheel_sha256"] in listed and out["image_check"]["equals_wheel"]
      and out["image_check"]["mismatches"] == 0 and len(out["pip_freeze"]) == 65)
Path("docs/results/hc-hermes-setup.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({"wheel_sha256_listed": out["package"]["wheel_sha256"] in listed,
                  "image_equals_wheel": out["image_check"]["equals_wheel"], "ok": ok}))
sys.exit(0 if ok else 1)
