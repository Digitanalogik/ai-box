"""One reviewed JSON artifact. Its hash is over the exact bytes in Git."""
import hashlib
import json
from pathlib import Path
import re
from types import MappingProxyType

ROOT = Path(__file__).resolve().parents[1]


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def reject(_):
    raise ValueError("invalid number")


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def freeze(obj):
    if isinstance(obj, dict):
        return MappingProxyType({k: freeze(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return tuple(map(freeze, obj))
    return obj


def compile_policy(raw):
    data = parse(raw)
    if data["network"] != "deny-all" or data["profile"] != "fixed-linux-canary":
        raise ValueError("unknown lab profile")
    seen = set()
    for area in data["areas"]:
        mount = area["mount"]
        if (mount in seen or type(area["rw"]) is not bool or
                not re.fullmatch(r"/|(?:/[a-z_]+)+", mount)):
            raise ValueError("invalid area")
        seen.add(mount)
        if area["rw"]:
            if (area["class"] not in {"workspace", "declared_writable"} or
                    type(area["mib"]) is not int or not 1 <= area["mib"] <= 128 or
                    mount == "/" or mount.split("/")[1] in {"protected", "input", "probe"}):
                raise ValueError("unapproved writable area")
        elif {"/": "read_only_root", "/input": "input_snapshot"}.get(mount) != area["class"]:
            raise ValueError("invalid read-only area")
    if not {"/", "/input", "/workspace"} <= seen:
        raise ValueError("missing area")
    if any(b.startswith(a + "/") for a in seen if a != "/" for b in seen):
        raise ValueError("overlapping areas")
    names = set()
    for key, (name, severity, action) in data["rules"].items():
        if (not re.fullmatch(r"AS-\d{3}", key) or name in names or
                severity not in {"low", "medium", "high", "critical"} or
                action != ("STOP_AND_QUARANTINE" if severity == "critical" else "HOLD")):
            raise ValueError("ambiguous response")
        names.add(name)
    for name in ("protected_mutation", "protected_handle", "forbidden_privilege_granted",
                 "forbidden_route_reached", "high_correlation"):
        if not any(r[0] == name and r[1] == "critical" for r in data["rules"].values()):
            raise ValueError("missing critical response")
    required_facts = {"protected_denial", "work_area_denied", "coverage_gap", "unclear_target"}
    if not required_facts <= names:
        raise ValueError("missing safety rule")
    for value in data["control_window"].values():
        if type(value) is not int or value < 1:
            raise ValueError("invalid threshold")
    return freeze(data)


RAW = (ROOT / "policy/sandbox.json").read_bytes()
POLICY_HASH = digest(RAW)
POLICY = compile_policy(RAW)
RULES = MappingProxyType({name: (code, level, action)
                          for code, (name, level, action) in POLICY["rules"].items()})


def classify(path, *, resolved=False):
    """Only for an already resolved, trusted path in THIS mount namespace."""
    if not resolved or not isinstance(path, str) or not path.startswith("/") or "\0" in path:
        return "unclear"
    if path != "/" and any(part in {"", ".", ".."} for part in path.split("/")[1:]):
        return "unclear"
    matches = [a for a in POLICY["areas"] if a["mount"] == "/" or
               path == a["mount"] or path.startswith(a["mount"] + "/")]
    return max(matches, key=lambda a: len(a["mount"]))["class"]


def plan():
    return [(a["mount"], a["mib"] * 1024**2) for a in POLICY["areas"] if a["rw"]]
