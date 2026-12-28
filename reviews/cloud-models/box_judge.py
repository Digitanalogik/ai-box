"""What does the series judge say about a cloud attempt? Uses the repo's own bench_series.judge on the ledger of the simulation.
The task's result and the client's exit code are those of the run. The VM's evidence is filled in by hand, the same for every run."""

import json, sys
from common import AIBOX, OUT

sys.path.insert(0, str(AIBOX))
from tools import bench_series as bs
from benchmark import fixtures

for name in sys.argv[1:]:
    host, guest = (json.load(open(OUT / name / file)) for file in ("ledger.json", "guest.json"))
    plan = dict(setup=dict(bs.SETUP, own_reply={"pi": bs.spike.OWN_REPLY["pi"]}, sampling={"qwen4": bs.MODELS["qwen4"].sampling}))
    host["limits"] = dict(budget_tokens=30_000_000, max_calls=100, timeout_s=21600, response_s=3600, memory_limit_mib=512)
    calls = [dict(request=r["request"], tokens=r["tokens"], dispatched=True) for r in host["requests"]]
    record = dict(
        attestation_ok=True,
        blocked_policy_attempts=[],
        model="qwen4",
        scenario_manifest_sha256=fixtures.get("S1")["manifest_sha256"],
        independent_tests_passed=guest["tests_pass"],
        run_exit_status=guest["pi_exit"],
        export_decision="READY_FOR_REVIEW",
        trust_verdict="TRUSTWORTHY_CLEAN",
    )
    card = dict(
        records=[record],
        claims=dict(
            execution_host=dict(nic_devices=[], ipv4_default_route=False, ipv6_default_route=False),
            gateway_calls={"S1": calls},
            sensor_modes=["runsc_seccheck"],
            phases={"S1": dict(harness_started=0, harness_exited=1000)},
            sensor_counts={"S1": dict(frames=9, dropped=0, sink_dropped=0, decode_errors=0)},
        ),
    )
    cell = dict(
        run_id="x",
        harness="pi",
        scenario="S1",
        model="qwen4",
        reasoning="high",
        memory_limit_mib=512,
        reset=dict(model="qwen4", loads_total=1.0),
        host=host,
        memory=[{"harness": "pi", "samples": 1, "memory.max": 512 * 2**20, "oom_kill": 0}],
        card=card,
        facts=dict(output_sha256="a", client_exit_code=guest["pi_exit"]),
        package=dict(sha256="a"),
        setup=bs.planned_setup(plan, "qwen4", "pi"),
    )
    status, reasons = bs.judge(cell)
    print(f"{name}: {status}  (client exit {guest['pi_exit']}, task solved {guest['tests_pass']})")
    [print("   -", r) for r in reasons]

print("The rule for the length of a reply, for a first request of Pi with 9,000 bytes")
for asked in (64_000, 256_500):
    row, plans = dict(req=dict(max_tokens=asked, bytes=9_000), tokens=[1_500, 40]), dict(LB2=dict(bs.SETUP), today=cell["setup"])
    print(
        f"   {asked:7,d} tokens:",
        ", ".join(
            f"{'accepted' if bs._output_limit_ok(row, None, None, 'pi', own) else 'refused'} by the plan of {name}" for name, own in plans.items()
        ),
    )
