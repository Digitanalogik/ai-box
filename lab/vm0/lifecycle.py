"""VM-0a lifecycle validator. Pure: observations in, a decision record out.

The validator models one attempt as a fixed sequence of observed stages:

    absent -> created -> inventory -> management -> isolation -> preflight
           -> case (idle) and case (erofs), either order -> collection

and a terminal preservation record. It never performs an action. It only
names the next allowed action from a closed vocabulary that has no delete,
destroy, stop, purge or cleanup verb. After the first blocking result the
only allowed action is local PRESERVE of what is already held. No guest
collection or retry may follow a failed case. A complete matching pair
allows one collection. Before creation an action may name the planned resource. After
creation every action carries the immutable ID; after any failure nothing
targets a name.

Every result keeps runtime_verified, release_enabled and advance false and
completeness UNPROVEN. Nothing here can recommend VM-1.
"""
from lab.vm0 import distribution, isolation, pair
from lab.vm0.evidence import compare_metadata
from lab.vm0.reasons import Findings
from lab.vm0.startup import VERSION
from lab.vm0.strict import (FINGERPRINT, HEX64, MAC, TOKEN, UUID, digest, has_keys,
                            is_int, is_list, is_text)
from tools.runsc_preflight import MAX_OUTPUT, parse_metadata

STAGES = ("absent", "created", "inventory", "management", "isolation", "preflight",
          "case", "case", "collection")
SETUP = ("absent", "created", "inventory", "management", "isolation", "preflight")
ACTION = {"absent": "LOOKUP_ABSENT", "created": "CREATE", "inventory": "INVENTORY",
          "management": "CHECK_MANAGEMENT", "isolation": "CUT_AND_VERIFY_ISOLATION",
          "preflight": "PREFLIGHT", "case": "RUN_CASE", "collection": "COLLECT"}
VERBS = tuple(ACTION.values()) + ("PRESERVE",)
BY_NAME = ("LOOKUP_ABSENT", "CREATE")          # the only verbs that may carry a name
SOURCE = {"absent": "host", "created": "host", "inventory": "host",
          "management": "controller", "isolation": "controller", "preflight": "controller",
          "case": "controller", "collection": "controller", "preservation": "controller"}
BASE = ("seq", "stage", "source")
KEYS = {
    "absent": ("lookup", "listing"),
    "created": ("create", "lookup"),
    "inventory": ("id", "owner_nonce", "disks", "base", "nics"),
    "management": ("id", "channel", "identity"),
    "isolation": ("id", "before", "cut", "after"),
    "preflight": ("approval", "manifest", "invocations", "version_text", "metadata_text"),
    "case": tuple(k for k in pair.CASE if k not in BASE),
    "collection": ("id", "transport_rc", "guest_manifest", "host_copy", "extracted"),
    "preservation": ("refs", "vm_kept", "disks_kept", "deleted"),
}
OPTIONAL = {"case": ("guest_report",)}         # opaque guest material, never read
HEADER = ("schema", "attempt_id", "planned_name", "owner_nonce", "platform", "dataset",
          "observations")
MAX_OBSERVATIONS = 16
NAMED_FTRUNCATE = ("syscall/ftruncate/enter", "syscall/ftruncate/exit")
INVARIANTS = {"runtime_verified": False, "release_enabled": False, "advance": False,
              "completeness": "UNPROVEN", "recommend_vm1": False}


def _absent(obs, ctx, f):
    lookup, listing = obs["lookup"], obs["listing"]
    if (not has_keys(lookup, ("name", "result", "code")) or lookup["name"] != ctx["name"]
            or not has_keys(listing, ("complete", "names", "ids"))
            or not is_list(listing["names"]) or not is_list(listing["ids"])
            or not all(is_text(x) for x in listing["names"])
            or not all(is_text(x, UUID, 36) for x in listing["ids"])):
        f.add("lifecycle.missing_evidence")
        return
    names, ids = listing["names"], listing["ids"]
    if len(names) != len(ids):
        f.add("lifecycle.contradictory")
    if len(set(names)) != len(names) or len(set(ids)) != len(ids):
        f.add("lifecycle.duplicate_id")
    listed = ctx["name"] in listing["names"]
    definitive = lookup["result"] == "not_found" and lookup["code"] == "no_such_resource"
    if lookup["result"] == "found" or listed:
        f.add("lifecycle.preexisting")
    if definitive and listed:
        f.add("lifecycle.contradictory")
    if (not definitive and lookup["result"] != "found") or listing["complete"] is not True:
        f.add("lifecycle.lookup_unknown")
    ctx["existing_ids"] = set(listing["ids"])


def _created(obs, ctx, f):
    create, lookup = obs["create"], obs["lookup"]
    status = create.get("status") if type(create) is dict else None
    if status == "collision":
        f.add("lifecycle.launch_collision")
    elif status == "failed":
        f.add("lifecycle.launch_failed")
    elif (status != "ok" or not has_keys(create, ("status", "rc"))
          or type(create["rc"]) is not int or create["rc"] != 0):
        f.add("lifecycle.creation_interrupted")
    if f:
        return
    keys = ("result", "name", "id", "owner_nonce", "host_key_fp")
    if not has_keys(lookup, keys) or lookup["result"] != "found":
        f.add("lifecycle.creation_interrupted")
        return
    if lookup["name"] != ctx["name"]:
        f.add("lifecycle.contradictory")
    if not is_text(lookup["id"], UUID, 36) or not is_text(lookup["host_key_fp"], FINGERPRINT, 50):
        f.add("lifecycle.missing_evidence")
        return
    if lookup["id"] in ctx["existing_ids"] or lookup["id"] in ctx["used_ids"]:
        f.add("lifecycle.id_reused")
    if lookup["owner_nonce"] != ctx["nonce"]:
        f.add("lifecycle.owner_mismatch")
    if not f:
        ctx["id"], ctx["host_key_fp"] = lookup["id"], lookup["host_key_fp"]


def _same_resource(obs, ctx, f, check_owner=False):
    if obs["id"] != ctx.get("id"):
        f.add("lifecycle.id_changed")
    if check_owner and obs["owner_nonce"] != ctx["nonce"]:   # absent counts as changed
        f.add("lifecycle.owner_changed")


def _inventory(obs, ctx, f):
    _same_resource(obs, ctx, f, check_owner=True)
    disks, base, nics = obs["disks"], obs["base"], obs["nics"]
    disk_keys = ("key", "role", "owner_nonce", "backing")
    if (not is_list(disks, 8) or not disks or not all(has_keys(d, disk_keys) for d in disks)
            or not has_keys(base, ("key", "sha256", "read_only", "owned"))
            or not has_keys(nics, ("inet", "mgmt"))
            or not all(is_text(d["key"]) for d in disks) or not is_text(base["key"])
            or not is_text(base["sha256"], HEX64, 64)
            or not is_text(nics["inet"], MAC, 17) or not is_text(nics["mgmt"], MAC, 17)):
        f.add("lifecycle.missing_evidence")
        return
    keys = [d["key"] for d in disks]
    if len(set(keys)) != len(keys) or base["key"] in keys or nics["inet"] == nics["mgmt"]:
        f.add("lifecycle.duplicate_id")
    if len(disks) != 1 or disks[0]["role"] != "overlay" or disks[0]["owner_nonce"] != ctx["nonce"]:
        f.add("lifecycle.disk_not_owned")
    elif disks[0]["backing"] != base["key"]:
        f.add("lifecycle.contradictory")
    if base["read_only"] is not True or base["owned"] is not False:
        f.add("lifecycle.base_writable")
    if not f:
        ctx["nics"] = dict(nics)


def _management(obs, ctx, f):
    _same_resource(obs, ctx, f)
    ch, ident = obs["channel"], obs["identity"]
    if (not has_keys(ch, ("kind", "transport_rc", "host_key_fp", "mac"))
            or not has_keys(ident, ("vm_id",)) or ch["kind"] != "ssh"):
        f.add("lifecycle.missing_evidence")
        return
    if type(ch["transport_rc"]) is not int or ch["transport_rc"] != 0 or ch["mac"] != ctx["nics"]["mgmt"]:
        f.add("lifecycle.management_unhealthy")
    if ch["host_key_fp"] != ctx["host_key_fp"]:
        f.add("lifecycle.host_key_mismatch")
    if ident["vm_id"] != ctx["id"]:
        f.add("lifecycle.identity_mismatch")


def _isolation(obs, ctx, f):
    res = isolation.check(obs, {"id": ctx["id"], "inet_mac": ctx["nics"]["inet"],
                                "mgmt_mac": ctx["nics"]["mgmt"], "host_key_fp": ctx["host_key_fp"]})
    ctx["isolation"] = res["status"]
    if res["status"] != "ISOLATED":
        f.add("lifecycle.isolation_unproven")
        f.extend(res["reasons"])


def _preflight(obs, ctx, f):
    """Distribution, then version, then metadata: three separate results."""
    d = distribution.compare(obs["approval"], obs["manifest"])
    report = {"distribution": "MATCH" if d["ok"] else "MISMATCH", "trust_origins": d["trust_origins"],
              "version": "NOT_RUN", "metadata": "NOT_RUN", "named_ftruncate": "NOT_RUN"}
    ctx["preflight"] = report
    invocations = obs["invocations"]
    if not is_list(invocations, 8) or not all(has_keys(i, ("purpose",)) for i in invocations):
        f.extend(("preflight.missing_evidence", "lifecycle.preflight_failed"))
        return
    purposes = [i["purpose"] for i in invocations]
    if not d["ok"]:
        f.add("lifecycle.preflight_failed")
        f.extend(d["reasons"])
        if purposes or obs["version_text"] is not None or obs["metadata_text"] is not None:
            f.add("distribution.invoked_after_mismatch")
        return
    if purposes != ["version", "metadata"] or not all(
            distribution.invocation_allowed(d, p) for p in purposes):
        f.add("preflight.missing_evidence")
    text = obs["version_text"]
    m = VERSION.fullmatch(text) if is_text(text, None, 128) else None
    if m is None or m[1] != obs["approval"]["release_ref"]:
        f.add("preflight.version_mismatch")
        report["version"] = "MISMATCH"
    else:
        report["version"] = "MATCH"
    meta = obs["metadata_text"]
    try:
        # The release prints the full point table, not just the requested subset.
        # Bound both code points and encoded bytes before parsing the table.
        if (type(meta) is not str or len(meta) > MAX_OUTPUT
                or len(meta.encode("utf-8")) > MAX_OUTPUT or compare_metadata(meta, "amd64")):
            raise ValueError("profile")
        points, _ = parse_metadata(meta)
        report["metadata"] = "MATCH"
        # Raw sysno points never satisfy the project's named ftruncate requirement.
        named = all(p in points for p in NAMED_FTRUNCATE)
        report["named_ftruncate"] = "PRESENT_UNTESTED" if named else "UNMET"
    except (ValueError, IndexError, KeyError):
        f.add("preflight.metadata_mismatch")
        report["metadata"] = "MISMATCH"
    if f:
        f.add("lifecycle.preflight_failed")
    else:
        ctx["version_text"], ctx["sentry_sha256"] = text, d["sha256"]["sentry"]


def _case(obs, ctx, f, raw_windows):
    key = obs["case_attempt_id"]
    raw = raw_windows.get(key) if type(raw_windows) is dict and type(key) is str else None
    res = pair.check_case(obs, raw, {"version_text": ctx.get("version_text"),
                                     "sentry_sha256": ctx.get("sentry_sha256")})
    if key == ctx["attempt_id"]:
        f.add("lifecycle.duplicate_id")
    if type(obs["runtime_id"]) is str and obs["runtime_id"] in ctx["used_ids"]:
        f.add("lifecycle.id_reused")                 # a runtime ID from an earlier attempt
    if res["case"] is None or res["case"] in ctx["case_results"]:
        f.add("lifecycle.case_missing")
    else:
        ctx["case_results"][res["case"]] = res
    ctx["case_obs"].append(obs)
    if not res["valid"]:
        f.add("lifecycle.case_failed")
        f.extend(res["reasons"])
    if len(ctx["case_obs"]) == 2 and not f:
        verdict = pair.check_pair(ctx["case_obs"], [ctx["case_results"][o["case"]]
                                                    for o in ctx["case_obs"]])
        ctx["pair"] = verdict["status"]
        if verdict["status"] != "MATCHED":
            f.add("lifecycle.case_failed")
            f.extend(verdict["reasons"])


def _collection(obs, ctx, f):
    _same_resource(obs, ctx, f)
    g, h = obs["guest_manifest"], obs["host_copy"]
    if (type(obs["transport_rc"]) is not int or not has_keys(g, ("files", "bytes", "sha256"))
            or not has_keys(h, ("bytes", "sha256")) or not is_text(g["sha256"], HEX64, 64)
            or not is_int(g["files"], 1, 4096) or not is_int(g["bytes"], 1)
            or not is_int(h["bytes"], 1) or not is_text(h["sha256"], HEX64, 64)):
        f.add("lifecycle.missing_evidence")
        return
    if obs["transport_rc"] != 0:
        f.add("lifecycle.collection_transport_error")
    elif h["sha256"] != g["sha256"] or h["bytes"] != g["bytes"]:
        f.add("lifecycle.collection_mismatch")
    if obs["extracted"] is not False:
        f.add("lifecycle.collection_extracted")
    if not f:
        ctx["collection"] = "OK"


HANDLERS = {"absent": _absent, "created": _created, "inventory": _inventory,
            "management": _management, "isolation": _isolation, "preflight": _preflight,
            "collection": _collection}


def _schema(obs, stage):
    allowed = set(BASE + KEYS[stage] + OPTIONAL.get(stage, ()))
    if set(obs) - allowed:
        return "lifecycle.unexpected_field"
    if not set(BASE + KEYS[stage]) <= set(obs):
        return "lifecycle.missing_evidence"
    return None


def _ref(obs):
    """Integrity reference for preservation: sequence number and canonical digest."""
    try:
        return {"seq": obs["seq"], "sha256": digest(obs)}
    except (TypeError, ValueError, KeyError, RecursionError):
        return None


def validate(attempt, raw_windows=None, used_names=frozenset(), used_ids=frozenset()):
    """Decision record for one attempt.

    raw_windows maps case_attempt_id to the private frame bytes of that case.
    used_names and used_ids come from the controller's registry of earlier
    attempts. Nothing is mutated.
    """
    f = Findings()
    ctx = {"existing_ids": set(), "used_ids": frozenset(used_ids), "case_results": {},
           "case_obs": [], "pair": "NOT_RUN", "collection": None, "preflight": None,
           "isolation": None, "id": None, "collection_attempted": False}
    if (not has_keys(attempt, HEADER) or attempt["schema"] != "vm0a-attempt/1"
            or not is_text(attempt["attempt_id"], TOKEN)
            or attempt["planned_name"] != f"vm0a-{attempt['attempt_id']}"
            or not is_text(attempt["owner_nonce"], HEX64, 64)
            or not is_list(attempt["observations"], 1000)):
        f.add("lifecycle.unexpected_field" if type(attempt) is dict and set(attempt) - set(HEADER)
              else "lifecycle.bad_header")
        return _finish(f, ctx, "header", None, [], 0, False)
    if attempt["platform"] != "linux-x86_64":
        f.add("lifecycle.platform_unsupported")
    if attempt["dataset"] != "synthetic":
        f.add("lifecycle.dataset_unsupported")
    if attempt["planned_name"] in used_names:
        f.add("lifecycle.name_reused")
    observations = attempt["observations"]
    if len(observations) > MAX_OBSERVATIONS:
        f.add("lifecycle.too_many_observations")
    if f:
        refs = [r for r in map(_ref, observations[:MAX_OBSERVATIONS]) if r]
        return _finish(f, ctx, "header", None, refs, 0, False)
    ctx.update(name=attempt["planned_name"], nonce=attempt["owner_nonce"],
               attempt_id=attempt["attempt_id"])

    refs, blocked_at, reached, index, last_seq, preserved = [], None, None, 0, 0, False
    for obs in observations:
        ref = _ref(obs)
        if preserved:                                   # preservation is terminal
            f.add("lifecycle.unsafe_transition")
            if ref:
                refs.append(ref)
            continue
        if ref is None or type(obs) is not dict or not is_int(obs.get("seq"), 1, 1 << 20):
            f.add("lifecycle.missing_evidence")
            blocked_at = blocked_at or "observation"
            continue
        if obs["seq"] <= last_seq:
            f.add("lifecycle.duplicate_seq")
            blocked_at = blocked_at or "observation"
        last_seq = max(last_seq, obs["seq"])
        stage = obs.get("stage")
        if stage == "preservation":
            local = Findings()
            problem = _schema(obs, stage)
            if problem:
                local.add(problem)
            elif obs["source"] != SOURCE[stage]:
                local.add("lifecycle.untrusted_source")
            else:
                if obs["vm_kept"] is not True or obs["disks_kept"] is not True or obs["deleted"] != []:
                    local.add("lifecycle.deletion_recorded")
                if (not is_list(obs["refs"], MAX_OBSERVATIONS)
                        or not all(has_keys(item, ("seq", "sha256"))
                                   and is_int(item["seq"], 1, 1 << 20)
                                   and is_text(item["sha256"], HEX64, 64)
                                   for item in obs["refs"])
                        or obs["refs"] != refs):
                    local.add("lifecycle.preservation_incomplete")
            f.extend(local.codes)
            preserved = not local
            if local:
                blocked_at = blocked_at or "preservation"
            refs.append(ref)
            continue
        refs.append(ref)
        if type(stage) is not str or stage not in ACTION:
            f.add("lifecycle.unknown_stage")
            blocked_at = blocked_at or "observation"
            continue
        # Record an attempted collection even when its schema or source is bad.
        # An action after a failure is evidence, never authority to continue.
        if stage == "collection":
            ctx["collection_attempted"] = True
        if blocked_at is not None:
            f.add("lifecycle.unsafe_transition")
            continue
        if index >= len(STAGES) or stage != STAGES[index]:
            f.add("lifecycle.out_of_order")
            blocked_at = blocked_at or stage
            continue
        problem = _schema(obs, stage)
        if problem is None and obs["source"] != SOURCE[stage]:
            problem = "lifecycle.untrusted_source"
        if problem:
            f.add(problem)
            blocked_at = blocked_at or stage
            continue
        local = Findings()
        if stage == "case":
            _case(obs, ctx, local, raw_windows)
        else:
            HANDLERS[stage](obs, ctx, local)
        f.extend(local.codes)
        if local:
            blocked_at = blocked_at or stage
        else:
            reached, index = stage, index + 1
    return _finish(f, ctx, blocked_at, reached, refs, index, preserved)


def _finish(f, ctx, blocked_at, reached, refs, index, preserved):
    blocked = bool(f)
    out = {"status": "BLOCKED" if blocked else "INCOMPLETE",
           "blocked_at": blocked_at if blocked else None, "reached": reached,
           "reasons": list(f.codes), "observations": len(refs), "preserve": refs,
           "preserved": preserved, "pair": ctx["pair"], "preflight": ctx["preflight"],
           "isolation": ctx["isolation"], "terminal": "PRESERVE_FOR_REVIEW", "label": "SIMULATED"}
    if not blocked and preserved and index == len(STAGES):
        out["status"] = "COMPLETE_PENDING_REVIEW"
    out["cases"] = {case: {k: r[k] for k in ("observation", "valid", "startup", "cut", "frames",
                                             "label", "attempt_absent", "reasons")}
                    for case, r in ctx["case_results"].items()}
    setup_done = index > STAGES.index("preflight")
    if blocked_at in SETUP or blocked_at in ("header", "observation"):
        out["setup"] = "BLOCKED"
    elif setup_done:
        out["setup"] = "OK"
    else:
        out["setup"] = "INCOMPLETE" if refs else "MISSING"
    if not ctx["collection_attempted"]:
        out["collection"] = "NOT_STARTED"
    elif ctx["collection"] == "OK" and ctx["pair"] == "MATCHED":
        out["collection"] = "OK"
    else:
        out["collection"] = "BLOCKED"
    out["next_actions"] = _plan(out, ctx, index, preserved)
    out["destructive_actions"] = sum(a["verb"] not in VERBS for a in out["next_actions"])
    out["decision_hint"] = ("FIX_SETUP" if out["setup"] != "OK" else
                            "FIX_COLLECTION" if out["collection"] != "OK" else "SIMULATION_ONLY")
    out.update(INVARIANTS)
    return out


def _plan(out, ctx, index, preserved):
    """Next allowed actions as data. Only LOOKUP_ABSENT and CREATE carry a name."""
    vm = ctx["id"]
    if preserved:
        return []
    preserve = {"verb": "PRESERVE", **({"id": vm} if vm else {})}
    if out["status"] == "BLOCKED":
        return [preserve]
    if index >= len(STAGES):
        return [preserve]
    stage = STAGES[index]
    if stage == "collection" and (ctx["pair"] != "MATCHED" or ctx["collection_attempted"]):
        return [preserve]
    if stage == "absent":
        return [{"verb": "LOOKUP_ABSENT", "name": ctx["name"]}]
    if stage == "created":
        return [{"verb": "CREATE", "name": ctx["name"], "owner_nonce": ctx["nonce"]}]
    if stage == "case":
        case = next(c for c in ("idle", "erofs") if c not in ctx["case_results"])
        return [{"verb": "RUN_CASE", "id": vm, "case": case}]
    return [{"verb": ACTION[stage], "id": vm}]
