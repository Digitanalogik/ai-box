"""Compile reviewed overlays without permitting base rule overrides."""
from dataclasses import dataclass
import json
from pathlib import Path

from controller import policy
from orchestrator.attest import AttestationSpec

_SOURCE = Path(__file__).with_name("profiles.json")
_GATEWAY = policy.ROOT / "gateway/config.json"
_BASE = "1f43f076905dee2b8912c30f722f79d56264097dd442c9b842e21fe85c443717"
_CLASSES = {"dev-strict": (1, "internal"), "benchmark-unarmed": (1, "synthetic"),
            "corporate-internal": (2, "internal")}
_MAX_RPM = {"dev-strict": 240}  # owner decision 2026-12-19; the other profiles stay at 30
_MAX_TOKENS = {"dev-strict": 262144}  # a whole context window, owner decision 2026-12-27; the other profiles stay at 64,000


@dataclass(frozen=True)
class Artifact:
    canonical: bytes
    digest: str
    spec: AttestationSpec


def compile_profile(name: str, profile=None) -> Artifact:
    if policy.POLICY_HASH != _BASE or policy.digest(
            (_SOURCE.parent.parent / "sandbox.json").read_bytes()) != _BASE:
        raise ValueError("base policy drift")
    profiles = policy.parse(_SOURCE.read_bytes())
    if set(profiles) != set(_CLASSES) or name not in _CLASSES:
        raise ValueError("unknown profile")
    classes = policy.parse(_GATEWAY.read_bytes()).get("data_classes")
    p = profiles[name] if profile is None else profile
    if not (type(p) is dict and set(p) == {"stage", "data_class", "network", "dlp_action",
                                         "max_tokens", "rpm", "attestation"}
            and type(p["stage"]) is int and (p["stage"], p["data_class"]) == _CLASSES[name]
            and type(classes) is list and p["data_class"] in classes
            and p["network"] == "internal" and p["dlp_action"] == "block"
            and type(p["max_tokens"]) is int and 0 < p["max_tokens"] <= _MAX_TOKENS.get(name, 64000)
            and type(p["rpm"]) is int and 0 < p["rpm"] <= _MAX_RPM.get(name, 30)):
        raise ValueError("unsafe profile")
    a = p["attestation"]
    if not (type(a) is dict and set(a) == {"uid", "gid", "writable", "veth", "tmp_mib", "default_routes"}
            and a["default_routes"] is False and type(a["writable"]) is list
            and all(type(path) is str for path in a["writable"])
            and type(a["veth"]) is str):
        raise ValueError("unsafe attestation")
    spec = AttestationSpec(uid=a["uid"], gid=a["gid"], writable=tuple(a["writable"]),
                           veth=a["veth"], tmp_mib=a["tmp_mib"])
    raw = json.dumps({"name": name, "base_sha256": _BASE, "profile": p},
                     sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return Artifact(raw, policy.digest(raw), spec)


def verify_profile(name: str, artifact: Artifact) -> None:
    if artifact != compile_profile(name):
        raise ValueError("profile drift")
