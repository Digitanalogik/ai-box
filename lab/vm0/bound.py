"""VM-0a v2: bind a complete simulated attempt to an independent plan and receipt.

Time model. A future controller and capture adapter would produce these
records in this order. Nothing here launches, captures or collects.

  T0 reservation  The controller reserves the attempt ID, owner nonce and
                  planned name, the approval and read-only target digests, and
                  for each case the case attempt ID, runtime ID, source epoch,
                  endpoint and window reference. No resource exists yet.
  T1 allocation   Right after CREATE the controller records the allocated VM
                  ID and the pinned host key. Both are bound before any case.
  T2 capture      After each case, an independent capture adapter hashes the
                  frames it captured and issues the window receipt.
  T3 ownership    After the second case the controller re-checks ownership.
                  Only a matched, bound pair with that fresh check may collect.
  T4 collection   After the single read-only copy, the adapter measures it.
  T5 final        assess() compares the complete attempt with the plan and
                  the receipt.

assess() authorizes nothing, also not retroactively. A complete result only
says that the evidence binds to the reservation. prefix_gate() models what a
controller would allow next for a growing prefix. Neither function builds a
plan or a receipt from the observations it judges. Every result keeps the five
offline invariants: runtime_verified, release_enabled, advance and
recommend_vm1 false and completeness UNPROVEN.

Specific bound.* diagnostics complement existing lifecycle reasons:
lifecycle.missing_evidence for absent or malformed plans and receipts,
lifecycle.contradictory where the plan and an observation disagree, and the
specific lifecycle, pair and distribution labels where they already fit.
"""
import copy

from lab.vm0 import distribution, lifecycle
from lab.vm0.pair import CASES, MAX_FRAMES
from lab.vm0.reasons import Findings
from lab.vm0.startup import ENDPOINT, check_startup
from lab.vm0.strict import (FINGERPRINT, HEX64, TOKEN, UUID, digest, has_keys, is_int,
                            is_list, is_text, window_digest)
from lab.vm0.wire import MAX_FRAME

PLAN = ("schema", "attempt_id", "owner_nonce", "planned_name", "vm_id", "host_key_fp",
        "approval_sha256", "target_sha256", "cases")
ALLOCATION = ("vm_id", "host_key_fp")
RESERVATION = tuple(k for k in PLAN if k not in ALLOCATION)
PLAN_CASE = ("case_attempt_id", "runtime_id", "source_epoch", "endpoint", "window_ref")
RECEIPT = ("schema", "windows", "collection", "plan_sha256")
WINDOW = ("ref", "sha256", "frames", "bytes")
COLLECTION = ("files", "bytes", "sha256")
OWNERSHIP = ("schema", "vm_id", "owner_nonce", "host_key_fp", "after_seq")
MAX_WINDOW_BYTES = MAX_FRAMES * MAX_FRAME
PRESTART = ("create", "list", "state")
CASE_PURPOSES = PRESTART + ("start", "pause", "resume", "wait")
ORDER = {stage: i for i, stage in enumerate(("header",) + tuple(dict.fromkeys(lifecycle.STAGES))
                                             + ("preservation",))}


def same(a, b):
    """Equality that never lets True stand in for 1 or a list for a tuple."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def _get(obj, *path):
    for key in path:
        if type(obj) is dict and type(key) is str and key in obj:
            obj = obj[key]
        elif type(obj) is list and type(key) is int and -len(obj) <= key < len(obj):
            obj = obj[key]
        else:
            return None
    return obj


def plan_ok(plan, allocated=True):
    """Complete types, keys, lengths and distinct identities of a plan or reservation."""
    if not has_keys(plan, PLAN if allocated else RESERVATION) or plan["schema"] != "vm0a-plan/1":
        return False
    if not (is_text(plan["attempt_id"], TOKEN) and is_text(plan["owner_nonce"], HEX64, 64)
            and same(plan["planned_name"], f"vm0a-{plan['attempt_id']}")
            and is_text(plan["approval_sha256"], HEX64, 64)
            and is_text(plan["target_sha256"], HEX64, 64)):
        return False
    if allocated and not (is_text(plan["vm_id"], UUID, 36)
                          and is_text(plan["host_key_fp"], FINGERPRINT, 50)):
        return False
    cases = plan["cases"]
    if type(cases) is not dict or set(cases) != set(CASES):
        return False
    for c in cases.values():
        if not (has_keys(c, PLAN_CASE) and is_text(c["case_attempt_id"], TOKEN)
                and is_text(c["runtime_id"], HEX64, 64) and is_int(c["source_epoch"], 1, 1 << 31)
                and is_text(c["endpoint"], ENDPOINT) and is_text(c["window_ref"], TOKEN)):
            return False
    a, b = cases["idle"], cases["erofs"]
    if any(same(a[k], b[k]) for k in PLAN_CASE):
        return False                              # every case identity is distinct
    ids = {plan["attempt_id"], a["case_attempt_id"], b["case_attempt_id"],
           a["window_ref"], b["window_ref"]}
    return len(ids) == 5


def allocation_ok(allocation):
    return (has_keys(allocation, ALLOCATION) and is_text(allocation["vm_id"], UUID, 36)
            and is_text(allocation["host_key_fp"], FINGERPRINT, 50))


def _window_ok(w):
    return (has_keys(w, WINDOW) and is_text(w["ref"], TOKEN) and is_text(w["sha256"], HEX64, 64)
            and is_int(w["frames"], 1, MAX_FRAMES) and is_int(w["bytes"], 1, MAX_WINDOW_BYTES))


def receipt_ok(receipt):
    if not has_keys(receipt, RECEIPT) or receipt["schema"] != "vm0a-receipt/1":
        return False
    windows, coll = receipt["windows"], receipt["collection"]
    if (type(windows) is not dict or set(windows) != set(CASES)
            or not all(_window_ok(w) for w in windows.values())
            or not is_text(receipt["plan_sha256"], HEX64, 64)):
        return False
    if same(windows["idle"]["ref"], windows["erofs"]["ref"]) \
            or same(windows["idle"]["sha256"], windows["erofs"]["sha256"]):
        return False
    return (has_keys(coll, COLLECTION) and is_int(coll["files"], 1, 4096)
            and is_int(coll["bytes"], 1) and is_text(coll["sha256"], HEX64, 64))


def measured(raw, ref):
    """The window record the capture adapter would issue for these private frames."""
    if (not is_list(raw, MAX_FRAMES) or not raw
            or not all(type(x) is bytes and 0 < len(x) <= MAX_FRAME for x in raw)):
        return None
    return {"ref": ref, "sha256": window_digest(raw), "frames": len(raw),
            "bytes": sum(map(len, raw))}


def _observations(attempt):
    obs = _get(attempt, "observations")
    return [o for o in obs if type(o) is dict] if is_list(obs, lifecycle.MAX_OBSERVATIONS) else []


def _by_stage(observations, stage):
    return [o for o in observations if o.get("stage") == stage]


class _Binding:
    """Binding failures with their stage, side and whether a fact was contradicted.

    definite=False marks evidence that is absent or malformed rather than a
    recorded fact that disagrees with the plan.
    """

    def __init__(self):
        self.f = Findings()
        self.stages = []
        self.sides = set()
        self.definite = []

    def fail(self, code, stage, side, definite=True):
        self.f.add(code)
        self.stages.append(stage)
        self.sides.add(side)
        if definite:
            self.definite.append(stage)

    def __bool__(self):
        return bool(self.f)


def _bind_header(attempt, plan, b, keys=("attempt_id", "planned_name")):
    for key in keys:
        if not same(_get(attempt, key), plan[key]):
            b.fail("lifecycle.contradictory", "header", "setup")
    if not same(_get(attempt, "owner_nonce"), plan["owner_nonce"]):
        b.fail("lifecycle.owner_mismatch", "header", "setup")


def _bind_allocation(observations, alloc, nonce, b):
    """Allocated VM ID, host key and nonce against every observation that names them."""
    for o in _by_stage(observations, "created"):
        if not same(_get(o, "lookup", "id"), alloc["vm_id"]):
            b.fail("lifecycle.id_changed", "created", "setup")
        if not same(_get(o, "lookup", "host_key_fp"), alloc["host_key_fp"]):
            b.fail("lifecycle.host_key_mismatch", "created", "setup")
        if not same(_get(o, "lookup", "owner_nonce"), nonce):
            b.fail("lifecycle.owner_mismatch", "created", "setup")
    for o in observations:
        stage = o.get("stage")
        if "id" in o and type(stage) is str and stage in ORDER and not same(o["id"], alloc["vm_id"]):
            b.fail("lifecycle.id_changed", stage, "setup" if stage != "collection" else "collection")
    for o in _by_stage(observations, "inventory"):
        if not same(o.get("owner_nonce"), nonce):
            b.fail("lifecycle.owner_mismatch", "inventory", "setup")
    for o in _by_stage(observations, "management"):
        if not same(_get(o, "identity", "vm_id"), alloc["vm_id"]):
            b.fail("lifecycle.id_changed", "management", "setup")
        if not same(_get(o, "channel", "host_key_fp"), alloc["host_key_fp"]):
            b.fail("lifecycle.host_key_mismatch", "management", "setup")
    for o in _by_stage(observations, "isolation"):
        if not same(_get(o, "after", "management", "host_key_fp"), alloc["host_key_fp"]):
            b.fail("lifecycle.host_key_mismatch", "isolation", "setup")


def _bind_approval(observations, plan, b):
    for o in _by_stage(observations, "preflight"):
        try:
            ok = same(digest(o.get("approval")), plan["approval_sha256"])
        except (TypeError, ValueError, RecursionError):
            ok = False
        if not ok:
            b.fail("lifecycle.preflight_failed", "preflight", "setup")
            b.fail("lifecycle.contradictory", "preflight", "setup")


def _bind_case(o, reserved, target, b):
    """One case observation against its reservation and the reserved target digest."""
    pairs = (("case_attempt_id", o.get("case_attempt_id")), ("runtime_id", o.get("runtime_id")),
             ("source_epoch", o.get("source_epoch")), ("endpoint", o.get("endpoint")),
             ("window_ref", _get(o, "window", "ref")),
             ("runtime_id", _get(o, "startup", "state", "id")),
             ("endpoint", _get(o, "startup", "listener", "endpoint")),
             ("source_epoch", _get(o, "startup", "listener", "epoch")))
    if not all(same(value, reserved[key]) for key, value in pairs):
        b.fail("lifecycle.contradictory", "case", "collection")
    actions = _get(o, "cut", "actions")
    if not is_list(actions):
        b.fail("lifecycle.missing_evidence", "case", "collection", definite=False)
        actions = []
    for action in actions:
        if type(action) is dict and "id" in action and not same(action["id"], reserved["runtime_id"]):
            b.fail("lifecycle.contradictory", "case", "collection")
    if not (same(_get(o, "hashes", "before"), target) and same(_get(o, "hashes", "after"), target)):
        b.fail("pair.different_target", "case", "collection")


def _bind_cases(observations, plan, b, complete=True):
    """Case observations against their reservations. A prefix may hold fewer cases."""
    cases = _by_stage(observations, "case")
    names = [c.get("case") for c in cases]
    known = [n for n in names if type(n) is str and n in CASES]
    if len(known) != len(names) or len(set(known)) != len(known) \
            or (complete and sorted(known) != sorted(CASES)):
        b.fail("lifecycle.case_missing", "case", "collection")
    for o in cases:
        name = o.get("case")
        if type(name) is str and name in plan["cases"]:
            _bind_case(o, plan["cases"][name], plan["target_sha256"], b)
    return {c.get("case"): c for c in cases if type(c.get("case")) is str}


def _bind_windows(cases, raw_windows, plan, receipt, b):
    """Private frames, the attempt's window records and the receipt, all against the plan."""
    keys = {c["case_attempt_id"] for c in plan["cases"].values()}
    if type(raw_windows) is not dict or set(raw_windows) != keys:
        b.fail("pair.raw_window_mismatch", "case", "collection", definite=False)
    for name, reserved in plan["cases"].items():
        raw = raw_windows.get(reserved["case_attempt_id"]) if type(raw_windows) is dict else None
        actual = measured(raw, reserved["window_ref"])
        issued = receipt["windows"][name]
        recorded = _get(cases.get(name), "window")
        if actual is None or not same(issued, actual) or not same(recorded, actual):
            b.fail("pair.raw_window_mismatch", "case", "collection")


def _bind_collection(observations, receipt, b):
    coll = receipt["collection"]
    found = _by_stage(observations, "collection")
    if len(found) != 1:
        b.fail("lifecycle.collection_mismatch", "collection", "collection")
        return
    o = found[0]
    guest = _get(o, "guest_manifest")
    copy_ = _get(o, "host_copy")
    if not same(guest, coll) or not same(copy_, {"bytes": coll["bytes"], "sha256": coll["sha256"]}):
        b.fail("lifecycle.collection_mismatch", "collection", "collection")


def assess(attempt, raw_windows, plan, receipt):
    """Final verifier. Reuses lifecycle.validate, then binds everything to plan and receipt.

    The inputs are never modified. A mismatch is BLOCKED with allowlisted reasons,
    no guest action and no preservation acknowledgement.
    """
    local = lifecycle.validate(attempt, raw_windows)
    b = _Binding()
    good_plan, good_receipt = plan_ok(plan), receipt_ok(receipt)
    if not good_plan:
        b.f.add("bound.plan_missing" if plan is None else "bound.plan_mismatch")
        b.fail("lifecycle.missing_evidence", "header", "setup", definite=False)
    if not good_receipt:
        b.f.add("bound.receipt_mismatch")
        b.fail("lifecycle.missing_evidence", "case", "collection", definite=False)
    observations = _observations(attempt)
    if good_plan:
        _bind_header(attempt, plan, b)
        _bind_allocation(observations, plan, plan["owner_nonce"], b)
        _bind_approval(observations, plan, b)
        cases = _bind_cases(observations, plan, b)
        if b.definite:
            b.f.add("bound.plan_mismatch")
        if good_receipt:
            try:
                planned = same(receipt["plan_sha256"], digest(plan))
            except (TypeError, ValueError, RecursionError):
                planned = False
            if not planned:
                b.f.add("bound.receipt_mismatch")
                b.fail("lifecycle.contradictory", "case", "collection")
            _bind_windows(cases, raw_windows, plan, receipt, b)
            _bind_collection(observations, receipt, b)
    if "pair.raw_window_mismatch" in b.f:
        b.f.add("bound.window_unbound")
    if "lifecycle.collection_mismatch" in b.f:
        b.f.add("bound.receipt_mismatch")
    contradicted = any(ORDER.get(s, 0) < ORDER["collection"] for s in b.definite)
    if contradicted and _by_stage(observations, "collection"):
        # The collection happened without a bound pair: no retroactive authorization.
        b.f.add("bound.collection_unauthorized")
        b.fail("lifecycle.unsafe_transition", "collection", "collection")
    return _result(local, b)


def _result(local, b):
    out = copy.deepcopy(local)
    ok = not b and local["status"] == "COMPLETE_PENDING_REVIEW"
    out["binding"] = {"plan": "BOUND" if ok else "NOT_BOUND",
                      "setup": "BLOCKED" if "setup" in b.sides else "OK",
                      "evidence": "BLOCKED" if "collection" in b.sides else "OK"}
    if not ok:
        reasons = Findings()
        reasons.extend(local["reasons"])
        reasons.extend(b.f.codes)
        if not reasons:
            reasons.add("lifecycle.missing_evidence")   # an incomplete attempt grants nothing
        stages = [s for s in b.stages if s in ORDER]
        out.update(status="BLOCKED", reasons=list(reasons.codes), preserved=False,
                   next_actions=[{"verb": "PRESERVE"}], destructive_actions=0,
                   blocked_at=local["blocked_at"] or (min(stages, key=ORDER.get) if stages else "header"),
                   pair="NOT_RUN" if local["pair"] == "NOT_RUN" else "UNMATCHED")
        if "setup" in b.sides:
            out["setup"] = "BLOCKED"
        if out["collection"] == "OK" or ("collection" in b.sides and out["collection"] != "NOT_STARTED"):
            out["collection"] = "BLOCKED"
        out["decision_hint"] = "FIX_SETUP" if out["setup"] != "OK" else "FIX_COLLECTION"
    out.update(lifecycle.INVARIANTS, live_collection_authorized=False, label="SIMULATED", terminal="PRESERVE_FOR_REVIEW")
    return out


# Prefix model ---------------------------------------------------------------

def _gate(status, next_actions, purposes, f, gates):
    out = {"status": status, "next_actions": next_actions, "purposes": list(purposes),
           "reasons": list(f.codes), "gates": gates, "destructive_actions": 0,
           "label": "SIMULATED", "terminal": "PRESERVE_FOR_REVIEW"}
    out.update(lifecycle.INVARIANTS, live_collection_authorized=False)
    return out


def _stop(f, gates, code=None):
    if code:
        f.add(code)
    return _gate("BLOCKED", [{"verb": "PRESERVE"}], (), f, gates)


def prefix_gate(attempt, raw_windows, reservation, allocation=None, *, captures=None,
                pending=None, ownership=None):
    """What a controller may do next for an attempt prefix. Pure; nothing runs.

    reservation   T0 plan without vm_id and host_key_fp (exact keys).
    allocation    T1 {"vm_id", "host_key_fp"}, required once CREATE is observed.
    captures      T2 {case: window receipt} from the capture adapter, per finished case.
    pending       evidence for the step about to happen: {"approval", "manifest"}
                  before PREFLIGHT, or {"case", "startup"} before a case starts.
    ownership     T3 fresh check after the second case, required before COLLECT.

    A failed preflight leaves no runtime purpose at all. An unverified start
    blocks the case. Any failure leaves only a local PRESERVE.
    """
    f = Findings()
    gates = {"reservation": "MISSING", "allocation": "NOT_NEEDED", "preflight": "NOT_RUN",
             "start": "NOT_RUN", "capture": "NOT_NEEDED", "ownership": "NOT_NEEDED"}
    if not plan_ok(reservation, allocated=False):
        f.add("bound.plan_missing" if reservation is None else "bound.plan_mismatch")
        return _stop(f, gates, "lifecycle.missing_evidence")
    gates["reservation"] = "BOUND"
    local = lifecycle.validate(attempt, raw_windows)
    if local["status"] == "BLOCKED":
        f.extend(local["reasons"])
        return _stop(f, gates)
    b = _Binding()
    _bind_header(attempt, reservation, b)
    observations = _observations(attempt)
    created = bool(_by_stage(observations, "created"))
    if not created and allocation is not None:
        return _stop(f, gates, "lifecycle.out_of_order")
    if created:
        if allocation is None:
            gates["allocation"] = "MISSING"
            f.add("lifecycle.missing_evidence")
            return _gate("HOLD", [], (), f, gates)      # record T1 before any further request
        if not allocation_ok(allocation):
            return _stop(f, gates, "lifecycle.missing_evidence")
        _bind_allocation(observations, allocation, reservation["owner_nonce"], b)
        gates["allocation"] = "BOUND"
    _bind_approval(observations, reservation, b)
    cases = _bind_cases(observations, reservation, b, complete=False)
    if b:
        f.add("bound.plan_mismatch")
        f.extend(b.f.codes)
        return _stop(f, gates)
    if _by_stage(observations, "preflight"):
        gates["preflight"] = "BOUND"
    # Raw buffers may contain a reserved, as yet unfinished window in old fixtures.
    # No extra identifiers, future receipts or stale pending steps may cross this gate.
    allowed_raw = {v["case_attempt_id"] for v in reservation["cases"].values()}
    if ((captures is not None and (type(captures) is not dict or set(captures) - set(cases)))
            or (raw_windows is not None and
                (type(raw_windows) is not dict or set(raw_windows) - allowed_raw))):
        return _stop(f, gates, "bound.window_unbound")
    # Every finished case needs its capture receipt before anything else happens.
    for name, o in cases.items():
        reserved = reservation["cases"][name]
        raw = raw_windows.get(reserved["case_attempt_id"]) if type(raw_windows) is dict else None
        receipt = captures.get(name) if type(captures) is dict else None
        if receipt is None:
            gates["capture"] = "MISSING"
            f.add("lifecycle.missing_evidence")
            return _gate("HOLD", [], (), f, gates)
        actual = measured(raw, reserved["window_ref"])
        if actual is None or not _window_ok(receipt) or not same(receipt, actual) \
                or not same(o.get("window"), actual):
            gates["capture"] = "MISMATCH"
            f.add("bound.window_unbound")
            return _stop(f, gates, "pair.raw_window_mismatch")
        gates["capture"] = "BOUND"
    nxt = local["next_actions"][0] if local["next_actions"] else None
    verb = nxt["verb"] if nxt else None
    if pending is not None and verb not in ("PREFLIGHT", "RUN_CASE"):
        return _stop(f, gates, "lifecycle.out_of_order")
    if ownership is not None and verb != "COLLECT":
        return _stop(f, gates, "lifecycle.out_of_order")
    if verb == "PRESERVE":
        return _gate("ALLOW", [{"verb": "PRESERVE"}], (), f, gates)
    vm = allocation["vm_id"] if created else None
    if verb in ("LOOKUP_ABSENT", "CREATE", "INVENTORY", "CHECK_MANAGEMENT",
                "CUT_AND_VERIFY_ISOLATION"):
        return _gate("ALLOW", [dict(nxt)], (), f, gates)
    if verb == "PREFLIGHT":
        if pending is None:
            return _gate("ALLOW", [dict(nxt)], (), f, gates)  # compare first, invoke nothing
        if not has_keys(pending, ("approval", "manifest")):
            gates["preflight"] = "BLOCKED"
            return _stop(f, gates, "lifecycle.missing_evidence")
        d = distribution.compare(pending["approval"], pending["manifest"])
        try:
            approved = same(digest(pending["approval"]), reservation["approval_sha256"])
        except (TypeError, ValueError, RecursionError):
            approved = False
        if not d["ok"] or not approved:
            gates["preflight"] = "BLOCKED"
            f.extend(d["reasons"])
            return _stop(f, gates, "lifecycle.preflight_failed")
        gates["preflight"] = "DISTRIBUTION_MATCH"
        return _gate("ALLOW", [dict(nxt)], ("version", "metadata"), f, gates)
    if verb == "RUN_CASE":
        name = nxt["case"]
        if pending is None:
            return _gate("ALLOW", [dict(nxt)], PRESTART, f, gates)
        if (not has_keys(pending, ("case", "startup")) or not same(pending["case"], name)):
            gates["start"] = "BLOCKED"
            return _stop(f, gates, "lifecycle.out_of_order")
        reserved = reservation["cases"][name]
        pre = _by_stage(observations, "preflight")[0]
        sentry = distribution.compare(pre["approval"], pre["manifest"])
        expect = {"runtime_id": reserved["runtime_id"], "endpoint": reserved["endpoint"],
                  "epoch": reserved["source_epoch"], "version_text": pre["version_text"],
                  "sentry_sha256": (sentry.get("sha256") or {}).get("sentry")}
        started = check_startup(pending["startup"], expect)
        if started["status"] != "READY":
            gates["start"] = "BLOCKED"
            f.extend(started["reasons"])
            return _stop(f, gates, "pair.startup_blocked")
        gates["start"] = "READY"
        return _gate("ALLOW", [dict(nxt)], CASE_PURPOSES, f, gates)
    if verb == "COLLECT":
        gates["ownership"] = "MISSING"
        if ownership is None:
            f.add("lifecycle.missing_evidence")
            return _gate("HOLD", [], (), f, gates)
        last_case = max(o["seq"] for o in _by_stage(observations, "case"))
        if (not has_keys(ownership, OWNERSHIP) or ownership["schema"] != "vm0a-ownership/1"
                or not same(ownership["vm_id"], allocation["vm_id"])
                or not same(ownership["host_key_fp"], allocation["host_key_fp"])
                or not same(ownership["owner_nonce"], reservation["owner_nonce"])
                or not same(ownership["after_seq"], last_case)):
            gates["ownership"] = "STALE_OR_MISMATCH"
            f.add("bound.collection_unauthorized")
            return _stop(f, gates, "lifecycle.owner_changed")
        # Legacy fixture label. This checks ordering only. It cannot consume a nonce.
        gates["ownership"] = "FRESH"
        return _gate("ALLOW", [{"verb": "COLLECT", "id": vm}], (), f, gates)
    return _gate("ALLOW" if verb else "HOLD", [dict(nxt)] if nxt else [], (), f, gates)
