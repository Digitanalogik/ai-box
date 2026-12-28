"""Runs the repo's own host relay (`run_pi`) against a mock service, with a fake `incus`.

box_host.py REPO DIALECT NAME [FAULTS_JSON] [MODEL] [LEVEL]      DIALECT: radiance, openrouter or openrouter-tls
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from common import OUT as RESULTS

REPO, DIALECT, NAME = sys.argv[1:4]
FAULTS = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
MODEL = sys.argv[5] if len(sys.argv) > 5 else "qwen4"
LEVEL = sys.argv[6] if len(sys.argv) > 6 else "high"
WORK = Path(__file__).resolve().parent
OUT = RESULTS / NAME
OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.iterdir():
    old.unlink()
sys.path.insert(0, REPO)
os.chdir(REPO)

VM = {
    "type": "virtual-machine",
    "status": "Running",
    "ephemeral": True,
    "expanded_config": {},
    "expanded_devices": {"root": {"type": "disk", "path": "/", "pool": "default"}, "eth0": {"type": "none"}},
}
(OUT / "faults.json").write_text(json.dumps(FAULTS))
TLS = DIALECT == "openrouter-tls"
service = subprocess.Popen(
    [
        sys.executable,
        "-I",
        str(WORK / "box_service.py"),
        DIALECT.removesuffix("-tls"),
        "8443" if TLS else "8000",
        str(OUT / "faults.json"),
        *([str(RESULTS / "tls")] if TLS else []),
    ]
)
if TLS:  # only this process sends the name openrouter.ai to the mock. The certificate is checked for real.
    import socket

    real = socket.create_connection
    socket.create_connection = lambda address, *a, **k: real(("127.0.0.1", 8443) if address == ("openrouter.ai", 443) else address, *a, **k)
    if not os.environ.get("SIM_UNTRUSTED"):
        os.environ["SSL_CERT_FILE"] = str(RESULTS / "tls" / "ca.pem")
with tempfile.TemporaryDirectory() as tmp:
    fake = Path(tmp, "incus")
    fake.write_text(f"""#!/bin/sh
if [ "$1" = query ]; then echo '{json.dumps(VM)}'; exit 0; fi
while [ "$1" != tools/m2_d1_spike.py ]; do shift; done
shift
THROWAWAY=yes PI_CLI={os.environ["PI_CLI"]} exec {sys.executable} -Bu {WORK}/box_guest.py {REPO} {OUT} "$@" 2>{OUT}/guest.err
""")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    os.environ["PATH"] = f"{tmp}{os.pathsep}{os.environ['PATH']}"
    os.environ["AIZEN_API_KEY"] = os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-" + "0" * 64  # not a real key
    try:
        if TLS:
            time.sleep(0.8)
        for _ in range(0 if TLS else 100):
            try:
                urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1)
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(0.05)
        from tools import m2_d1_spike as spike

        more = {"max_usd": float(os.environ["SIM_MAX_USD"])} if "SIM_MAX_USD" in os.environ else {}
        try:
            ledger = spike.run_pi(
                "sim-" + NAME.replace("_", "-")[:30],
                False,
                "local:ib-sim",
                "pi",
                model=MODEL,
                reasoning=LEVEL,
                scenarios=(os.environ.get("SIM_SCENARIO", "S1"),),
                **more,
            )
        except spike.SessionAborted as exc:
            ledger = exc.ledger
        except Exception as exc:  # noqa: BLE001 - refused before the session
            ledger = dict(refused=f"{type(exc).__name__}: {exc}")
    finally:
        service.terminate()
        service.wait()
(OUT / "ledger.json").write_text(json.dumps(ledger, indent=1))
log = [json.loads(line) for line in (OUT / "faults.log.jsonl").read_text().splitlines()] if (OUT / "faults.log.jsonl").exists() else []
guest = json.loads((OUT / "guest.json").read_text()) if (OUT / "guest.json").exists() else {}
print(f"=== {NAME}  [{DIALECT}] faults={FAULTS or None}")
print(
    "  host   matched:",
    ledger.get("matched"),
    "| calls settled on host:",
    len(ledger.get("requests", [])),
    "| error:",
    ledger.get("error") or ledger.get("refused"),
)
check = ledger.get("usage_check")
print(
    "  host   usage_check:",
    None if check is None else {k: check[k] for k in ("settled", "unaccounted", "problems", "calls_usd", "charged_usd") if k in check},
)
print(
    "  host   finish per call:", [r["finish"] for r in ledger.get("requests", [])], "| ttft_ms:", [r["ttft_ms"] for r in ledger.get("requests", [])]
)
if any("cloud" in r for r in ledger.get("requests", [])):
    print("  host   per call:", [(r["cloud"]["provider"], round(r["cloud"]["cost_usd"], 7), r["cloud"]["refused"]) for r in ledger["requests"]])
for extra in ("cost_usd", "cost_check"):
    if extra in ledger:
        print(f"  host   {extra}:", json.dumps(ledger[extra]))
print(
    "  client pi exit:",
    guest.get("pi_exit"),
    "| task tests pass:",
    guest.get("tests_pass"),
    "| stderr:",
    (guest.get("pi_stderr") or "").strip()[-230:].replace("\n", " / "),
)
print(
    "  gateway decisions:",
    [(e["decision"], e.get("deny_reason") or e.get("http.status")) for e in guest.get("audit", [])],
    "| ledger:",
    [c["state"] for c in guest.get("ledger", [])],
)
print(
    "  service saw",
    len(log),
    "requests; assistant fields replayed:",
    [r["assistant_fields"] for r in log if r["assistant_fields"]][:1],
    "| max_tokens:",
    [r["max_tokens"] for r in log][:2],
)
if NAME == "sketch" and log:
    print("  on the wire:", {k: log[-1][k] for k in ("path", "model", "provider", "fields")})
