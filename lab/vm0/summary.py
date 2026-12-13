"""The only VM-0a output meant to leave the experiment.

Every field is chosen from a fixed allowlist and every value from a closed
vocabulary or a bounded count. No identifier, path, argument, digest, error
text, guest field or raw byte is copied. Unknown values become REDACTED.
"""
from lab.vm0.lifecycle import STAGES, VERBS
from lab.vm0.reasons import REASONS

STATUS = ("BLOCKED", "INCOMPLETE", "COMPLETE_PENDING_REVIEW")
BLOCKED_AT = (None, "header", "observation", "preservation") + tuple(dict.fromkeys(STAGES))
SETUP = ("OK", "BLOCKED", "INCOMPLETE", "MISSING")
COLLECTION = ("OK", "BLOCKED", "INCOMPLETE", "NOT_STARTED")
PAIR = ("MATCHED", "UNMATCHED", "NOT_RUN")
ISOLATION = (None, "ISOLATED", "FAILED", "INCONCLUSIVE")
OBSERVATION = ("EROFS_OBSERVED", "IDLE_PATTERN_ONLY", "INCONCLUSIVE", "INVALID")
CUT = (None, "CLEAN_LOCAL", "LOSSY", "ASYNC", "EMPTY", "INVALID")
STARTUP = ("READY", "BLOCKED")
CHECK = ("MATCH", "MISMATCH", "NOT_RUN")
NAMED = ("UNMET", "PRESENT_UNTESTED", "NOT_RUN")
HINT = ("FIX_SETUP", "FIX_COLLECTION", "SIMULATION_ONLY")
MAX_REASONS = 32
MAX_COUNT = 1 << 20


def _pick(value, allowed):
    return value if value in allowed else "REDACTED"


def _count(value):
    return value if type(value) is int and 0 <= value <= MAX_COUNT else -1


def _reasons(obj):
    values = obj.get("reasons")
    if type(values) is not list:
        return []
    return [c for c in values[:MAX_REASONS] if type(c) is str and c in REASONS]


def summarize(result):
    """Bounded aggregate of a lifecycle.validate result."""
    r = result if type(result) is dict else {}
    cases = r.get("cases") if type(r.get("cases")) is dict else {}
    pre = r.get("preflight") if type(r.get("preflight")) is dict else {}
    actions = r.get("next_actions") if type(r.get("next_actions")) is list else []
    verbs = [a.get("verb") for a in actions[:4] if type(a) is dict]
    out = {
        "schema": "vm0a-summary/1",
        "dataset": "SYNTHETIC",
        "label": "SIMULATED",
        "status": _pick(r.get("status"), STATUS),
        "blocked_at": _pick(r.get("blocked_at"), BLOCKED_AT),
        "setup": _pick(r.get("setup"), SETUP),
        "collection": _pick(r.get("collection"), COLLECTION),
        "isolation": _pick(r.get("isolation"), ISOLATION),
        "preflight": {k: _pick(pre.get(k, "NOT_RUN"), CHECK) for k in ("distribution", "version", "metadata")},
        "named_ftruncate": _pick(pre.get("named_ftruncate", "NOT_RUN"), NAMED),
        "trust_origins": _count(pre.get("trust_origins", 0)),
        "pair": _pick(r.get("pair"), PAIR),
        "cases": {},
        "reasons": _reasons(r),
        "counts": {"observations": _count(r.get("observations")), "frames": 0},
        "next_actions": [_pick(v, VERBS) for v in verbs],
        "destructive_actions": sum(v not in VERBS for v in verbs),
        "preserved": r.get("preserved") is True,
        "terminal": "PRESERVE_FOR_REVIEW",
        "decision_hint": _pick(r.get("decision_hint"), HINT),
        # Fixed for every VM-0a result, whatever the input claims.
        "runtime_verified": False, "release_enabled": False, "advance": False,
        "completeness": "UNPROVEN", "recommend_vm1": False,
    }
    frames = 0
    for name in ("idle", "erofs"):
        c = cases.get(name)
        if type(c) is not dict:
            continue
        n = _count(c.get("frames"))
        frames = -1 if n < 0 or frames < 0 else frames + n     # -1 marks an invalid count
        out["cases"][name] = {
            "observation": _pick(c.get("observation"), OBSERVATION),
            "startup": _pick(c.get("startup"), STARTUP),
            "cut": _pick(c.get("cut"), CUT),
            "attempt_absent": "NOT_INFERRED",
            "reasons": _reasons(c),
        }
    out["counts"]["frames"] = _count(frames)
    return out
