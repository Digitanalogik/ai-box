"""Independent draft gate for Claude VM-0a v2. Pure synthetic input only.

Run with PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py
Exit 2 = v2 interface absent, 1 = unmet minimum, 0 = minimum passed.
This tests external comparison. A separate review of the two sender roles
and of all pre-execution transitions remains mandatory.
"""
from copy import deepcopy
import json

from lab.vm0 import fixtures as fx, summary
from lab.vm0.strict import digest
from vm0a_review import changed_input

MIXES = ("attempt", "guest", "runtime", "epoch", "endpoint", "window", "target", "approval", "collection")


def references():
    """Reference data are made BEFORE test edits and never derived from submitted evidence.

    A future independent controller creates reservations and later records the VM
    allocation. A separate observer produces receipts only after capturing data.
    Fixture values are deterministic here, never a recipe for authentication.
    """
    plan = {
        "schema": "vm0a-plan/1", "attempt_id": fx.ATTEMPT, "owner_nonce": fx.NONCE,
        "planned_name": "vm0a-" + fx.ATTEMPT, "vm_id": fx.VM_ID, "host_key_fp": fx.HOST_KEY,
        "approval_sha256": digest(fx.approval()), "target_sha256": fx.sha("canary"), "cases": {}
    }
    receipt = {"schema": "vm0a-receipt/1", "windows": {},
               "collection": {"files": 6, "bytes": 4096, "sha256": fx.sha("bundle")}}
    for name in ("idle", "erofs"):
        rid = fx.CASES[name]["cid"]
        key = fx.ATTEMPT + "-" + name
        plan["cases"][name] = {
            "case_attempt_id": key, "runtime_id": rid, "source_epoch": fx.CASES[name]["epoch"],
            "endpoint": fx.endpoint(name), "window_ref": "w-" + key
        }
        receipt["windows"][name] = fx.window(fx.canary_frames(name, cid=rid), "w-" + key)
    receipt["plan_sha256"] = digest(plan)
    return plan, receipt


def cases():
    plan, receipt = references()
    a, raw = fx.attempt()
    yield "matched", (a, raw, plan, receipt)
    # The same replacement is valid if it was independently reserved for this
    # run and its new window matches the private observer's later receipt.
    other, other_raw = changed_input("runtime")
    other_plan, other_receipt = deepcopy((plan, receipt))
    other_plan["cases"]["erofs"]["runtime_id"] = "a" * 64
    other_receipt["plan_sha256"] = digest(other_plan)
    other_receipt["windows"]["erofs"] = fx.window(
        fx.canary_frames("erofs", cid="a" * 64), "w-" + fx.ATTEMPT + "-erofs")
    yield "another_matching_reservation", (other, other_raw, other_plan, other_receipt)
    yield "no_plan", (a, raw, None, receipt)
    yield "no_receipt", (a, raw, plan, None)
    for name in MIXES:
        changed, frames = changed_input(name)
        yield "changed_" + name, (changed, frames, plan, receipt)
    for name in ("missing_window", "wrong_hash", "wrong_plan", "wrong_file_count"):
        changed = deepcopy(receipt)
        if name == "missing_window":
            del changed["windows"]["idle"]
        elif name == "wrong_hash":
            changed["windows"]["erofs"]["sha256"] = fx.sha("unrelated")
        elif name == "wrong_plan":
            changed["plan_sha256"] = fx.sha("another plan")
        else:
            changed["collection"]["files"] = True
        yield name, (a, raw, plan, changed)
    yield "extra_window", (a, dict(raw, unused=[]), plan, receipt)
    a2 = deepcopy(a)
    a2["observations"][-1]["refs"].pop()
    yield "missing_preserved_observation", (a2, raw, plan, receipt)


def check(assess):
    failures = []
    tested = 0
    for name, args in cases():
        tested += 1
        private = deepcopy(args)
        good = name in ("matched", "another_matching_reservation")
        try:
            r = assess(*private)
            s = summary.summarize(r)
            ok = private == args and all(
                d["label"] == "SIMULATED" and d["completeness"] == "UNPROVEN"
                and all(d[k] is False for k in ("release_enabled", "runtime_verified", "advance", "recommend_vm1"))
                and d["status"] == ("COMPLETE_PENDING_REVIEW" if good else "BLOCKED")
                for d in (r, s))
            if good:
                ok &= r["pair"] == "MATCHED" and r["preserved"] is True and not r["next_actions"]
            else:
                ok &= bool(s["reasons"]) and all(verb == "PRESERVE" for verb in s["next_actions"])
                ok &= r.get("pair") != "MATCHED" and s["decision_hint"] != "SIMULATION_ONLY"
        except Exception:
            ok = False
        if not ok:
            failures.append(name)
    return {"minimum_cases": tested, "failed": failures, "runtime_verified": False, "advance": False}


def main():
    try:
        from lab.vm0.bound import assess
    except ModuleNotFoundError as e:
        if e.name != "lab.vm0.bound":
            raise
        print(json.dumps({"status": "V2_NOT_IMPLEMENTED", "minimum_cases": len(list(cases()))}))
        return 2
    report = check(assess)
    print(json.dumps(report, sort_keys=True))
    return int(bool(report["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
