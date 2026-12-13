"""W02 independent synthetic review. Run from repository root with PYTHONPATH=.
Reads project data only. No listener, launcher, system calls to gVisor or guest interaction.
"""
import json
from lab.vm0 import fixtures as fx, lifecycle as lc, summary, before, doubles, evidence
RAW_CONTEXT = "time|thread_id|task_start_time|group_id|thread_group_start_time|container_id|credentials|cwd|process_name|parent_thread_group_id|is_exec_session"

def raw_lines():
    return [f"Name: syscall/sysno/{i}/{side}, optional fields: [], context fields: [{RAW_CONTEXT}]\n"
            for i in range(472) for side in ('enter','exit')]

def projected_metadata():
    # A conservative synthetic projection, not the complete release output.
    named = [s + '\n' for s in fx.metadata_text().splitlines() if s.startswith('Name: ') and 'syscall/sysno/' not in s and ', optional fields:' in s]
    lines = sorted(raw_lines() + named)
    return f'POINTS ({len(lines)})\n' + ''.join(lines) + '\nSINKS (1)\nName: remote\n'


def check_invariants(r):
    s = summary.summarize(r)
    for result in (r, s):
        if (result["label"] != "SIMULATED" or result["completeness"] != "UNPROVEN"
                or any(result[k] is not False for k in ("release_enabled", "runtime_verified",
                                                       "advance", "recommend_vm1"))):
            raise AssertionError("an offline result was promoted")
    return r


def record(obs, raw, *, done=True, header=None):
    a, _ = fx.attempt(obs, preserve=done, **(header or {}))
    return check_invariants(lc.validate(a, raw))


def changed_input(case):
    """Change one linked set together, keeping all other fixture data fixed.

    Rebuild the receipt afterwards. This models accepting unrelated observations
    at ingest. It does not claim that a prior signed receipt was changed.
    """
    obs, raw = fx.stages()
    c = obs[7]
    h = {}
    if case == "attempt":
        h = dict(attempt_id="a0002", planned_name="vm0a-a0002")
        for i in (0, 1):
            obs[i]["lookup"]["name"] = h["planned_name"]
    elif case == "guest":
        vm = "065e3050-d878-4050-9521-697d8b63bdbe"
        obs[1]["lookup"]["id"] = obs[3]["identity"]["vm_id"] = vm
        for i in (2, 3, 4, 8):
            obs[i]["id"] = vm
    elif case == "runtime":
        rid = "a" * 64
        frames = fx.canary_frames("erofs", cid=rid)
        raw[c["case_attempt_id"]] = frames
        c["window"] = fx.window(frames, c["window"]["ref"])
        c["runtime_id"] = c["startup"]["state"]["id"] = rid
        for action in c["cut"]["actions"]:
            if "id" in action:
                action["id"] = rid
    elif case == "epoch":
        c["source_epoch"] = c["startup"]["listener"]["epoch"] = 43
        for i in (1, 3):
            c["cut"]["actions"][i]["result"]["conns"][0]["epoch"] = 43
    elif case == "endpoint":
        c["endpoint"] = c["startup"]["listener"]["endpoint"] = "/run/vm0a/another/sink"
        c["startup"]["session"] = fx.expected_session(c["endpoint"])
    elif case == "window":
        c["window"]["ref"] = "w-different"
    elif case == "target":
        for i in (6, 7):
            obs[i]["hashes"].update(before=fx.sha("else"), after=fx.sha("else"))
    elif case == "approval":
        for k in ("approval", "manifest"):
            obs[5][k]["members"][0]["sha256"] = fx.sha("other")
    elif case == "collection":
        obs[8]["host_copy"]["sha256"] = obs[8]["guest_manifest"]["sha256"] = fx.sha("other")
    else:
        raise ValueError("unknown fixture")
    a, _ = fx.attempt(obs, **h)
    return a, raw


def mixed(case):
    a, raw = changed_input(case)
    r = check_invariants(lc.validate(a, raw))
    return dict(status=r["status"], pair=r["pair"], release_enabled=r["release_enabled"])


def diagnose():
    from unittest.mock import patch
    from collections import Counter
    calls = Counter()
    orig = doubles.FakeHost.handle

    def track(self, action, obs):
        calls[action["verb"]] += 1
        return orig(self, action, obs)

    def wrong_source(o):
        o["source"] = "guest"

    with patch.object(doubles.FakeHost, "handle", track):
        try:
            r, _, _ = doubles.drive({("case", "idle"): wrong_source, "collection": wrong_source})
            check_invariants(r)
            end = r["status"] if r["preserved"] and not r["next_actions"] else "NO_RECEIPT"
        except AssertionError as error:
            if str(error) != "no terminal state within the step bound":
                raise
            end = "STEP_BOUND"
    obs, raw = fx.stages()
    wrong_source(obs[6])
    early = record(obs[:7], raw, done=False)
    late = record(obs[:7] + [dict(obs[8], seq=8)], raw, done=False)
    obs, raw = fx.stages()
    obs[5]["metadata_text"] = projected_metadata()
    pre = record(obs[:6], raw, done=False)
    controls = {
        "matrix": sum(row["pass"] for row in before.rows()),
        "first_failure_actions": [a["verb"] for a in early["next_actions"]],
        "late_rejected": "lifecycle.unsafe_transition" in late["reasons"],
        "combined_fault": {"collect": calls["COLLECT"], "preserve": calls["PRESERVE"], "end": end},
        "metadata_bytes": len(projected_metadata().encode()),
        "profile_errors": len(evidence.compare_metadata(projected_metadata(), "amd64")),
        "metadata_status": pre["preflight"]["metadata"]
    }
    groups = ("attempt", "guest", "runtime", "epoch", "endpoint", "window", "target", "approval", "collection")
    diagnostics = {k: mixed(k) for k in groups}
    return {"offline_only": True, "controls": controls, "requires_external_plan": diagnostics,
            "substitutions_accepted_locally": sum(v["status"] == "COMPLETE_PENDING_REVIEW"
                                                   for v in diagnostics.values())}


if __name__ == "__main__":
    # A diagnostic, no acceptance or release decision. Changes need independent review.
    print(json.dumps(diagnose(), sort_keys=True, indent=2))
