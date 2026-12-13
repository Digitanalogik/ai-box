"""Approval record against a measured distribution manifest. Pure; no I/O.

Both inputs are data. This module never reads a file, runs a binary or
approves a pin. A match only says that the measured members equal an
externally supplied approval; it does not make the runtime verified.

Source facts, gVisor 45c1d7d9be43d6c6f93656c5abe3b507d6073f59:
runsc/gvisorbinaries/gvisorbinaries.go L65-L79 names the sidecars under
gvisor-bin/, L84 lets GVISOR_SIDECAR_BINARIES_DIR redirect them and L299-L316
accepts any regular executable file found through os.Stat. sandbox.go
L1266-L1296 boots the sentry through gvisor-sentry-prewarmer. The release
mirror workflow republishes the same publisher's files.
"""
import re

from lab.vm0.reasons import Findings
from lab.vm0.strict import (HEX64, HEX128, TOKEN, MAX_ITEMS, digest, has_keys,
                            is_int, is_list, is_text)

SUPPORTED_ARCH = "x86_64"
ROLES = {"runsc": "runsc",
         "sentry": "gvisor-bin/gvisor_sentry",
         "prewarmer": "gvisor-bin/gvisor-sentry-prewarmer"}
# A channel belongs to one publisher. The GitHub release is a mirror.
CHANNEL_PUBLISHER = {"gcs-bucket": "gvisor", "github-release-mirror": "gvisor"}
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*")
MODE = re.compile(r"[0-7]{4}")              # includes setuid, setgid and sticky bits
MAX_SIZE = 1 << 31
# Runtime purposes a later launcher could ask for. There is no cleanup,
# kill or delete purpose: a mismatch, or any doubt, means no invocation.
PURPOSES = ("version", "metadata", "create", "list", "start", "pause", "resume",
            "state", "wait")

APPROVAL = ("schema", "approval_id", "release_ref", "source_commit", "arch",
            "archive", "publishers", "channels", "members")
MANIFEST = ("schema", "release_ref", "source_commit", "arch", "archive",
            "channel", "members", "measured_by")
A_MEMBER = ("path", "role", "type", "mode", "size", "sha256")
M_MEMBER = ("path", "type", "mode", "size", "sha256", "nlink")


def _members(items, keys, findings):
    """Index members by path. Structural problems are findings, not exceptions."""
    out = {}
    if not is_list(items) or not items:
        findings.add("distribution.missing_evidence")
        return out
    for item in items:
        if not has_keys(item, keys):
            findings.add("distribution.missing_evidence")
            continue
        path = item["path"]
        if (not is_text(path, PATH, 128)
                or any(part in (".", "..") for part in path.split("/"))):
            findings.add("distribution.bad_path")
            continue
        if path in out:
            findings.add("distribution.duplicate_member")
            continue
        if "role" in item and not is_text(item["role"], TOKEN):
            findings.add("distribution.missing_evidence")
            continue
        if item["type"] != "file":
            findings.add("distribution.irregular_member")
        if "nlink" in item and not is_int(item["nlink"], 1, 1):
            findings.add("distribution.linked_member")
        mode = item["mode"]
        if not is_text(mode, MODE, 4):
            findings.add("distribution.missing_evidence")
        elif int(mode, 8) & 0o7022 or (path in ROLES.values() and (int(mode, 8) & 0o111) == 0):
            findings.add("distribution.unsafe_mode")
        if not is_int(item["size"], 1, MAX_SIZE) or not is_text(item["sha256"], HEX64, 64):
            findings.add("distribution.missing_evidence")
        out[path] = item
    return out


def _channel(item):
    return (has_keys(item, ("publisher", "channel"))
            and is_text(item["publisher"], TOKEN) and is_text(item["channel"], TOKEN))


def compare(approval, manifest):
    """Return a decision record. Every mismatch blocks every invocation."""
    f = Findings()
    if not has_keys(approval, APPROVAL, ("note",)) or not has_keys(manifest, MANIFEST):
        f.add("distribution.missing_evidence")
        return _result(f, None, 0)
    if (approval["schema"] != "vm0a-approval/1" or not is_text(approval["approval_id"], TOKEN)
            or manifest["schema"] != "vm0a-manifest/1"
            or manifest["measured_by"] != "controller"):
        f.add("distribution.missing_evidence")
    if (approval["release_ref"] != manifest["release_ref"]
            or approval["source_commit"] != manifest["source_commit"]
            or not is_text(approval["release_ref"], re.compile(r"release-[0-9]{8}\.[0-9]+"))
            or not is_text(approval["source_commit"], re.compile(r"[0-9a-f]{40}"))):
        f.add("distribution.release_mismatch")
    if approval["arch"] != SUPPORTED_ARCH:
        f.add("distribution.unsupported_arch")
    if manifest["arch"] != approval["arch"]:
        f.add("distribution.arch_mismatch")
    a_arc, m_arc = approval["archive"], manifest["archive"]
    if (not has_keys(a_arc, ("name", "sha512")) or not has_keys(m_arc, ("name", "sha512"))
            or not is_text(a_arc["name"], PATH, 64)
            or not is_text(a_arc["sha512"], HEX128, 128) or a_arc != m_arc):
        f.add("distribution.archive_mismatch")

    channels = approval["channels"]
    publishers = approval["publishers"]
    origins = set()
    if (not is_list(channels, 8) or not channels or not all(map(_channel, channels))
            or not is_list(publishers, 8) or not publishers
            or not all(is_text(p, TOKEN) for p in publishers)):
        f.add("distribution.missing_evidence")
    else:
        for c in channels:
            known = CHANNEL_PUBLISHER.get(c["channel"])
            if known is not None and known != c["publisher"]:
                f.add("distribution.mirror_counted_twice")
            origins.add(known or c["publisher"])
        if len(set(publishers)) != len(publishers) or set(publishers) != origins:
            f.add("distribution.mirror_counted_twice")
        if not _channel(manifest["channel"]) or manifest["channel"] not in channels:
            f.add("distribution.unknown_channel")

    approved = _members(approval["members"], A_MEMBER, f)
    measured = _members(manifest["members"], M_MEMBER, f)
    for role, path in ROLES.items():
        if [p for p, m in approved.items() if m["role"] == role] != [path]:
            f.add("distribution.role_missing")
    if any(m["role"] not in ROLES and m["role"] != "sidecar" for m in approved.values()):
        f.add("distribution.missing_evidence")
    for path in approved.keys() - measured.keys():
        f.add("distribution.missing_member")
    for path in measured.keys() - approved.keys():
        f.add("distribution.extra_member")
    for path in approved.keys() & measured.keys():
        a, m = approved[path], measured[path]
        if a["type"] != m["type"]:
            f.add("distribution.irregular_member")
        if a["mode"] != m["mode"]:
            f.add("distribution.mode_mismatch")
        if a["size"] != m["size"]:
            f.add("distribution.size_mismatch")
        if a["sha256"] != m["sha256"]:
            f.add("distribution.hash_mismatch")
    if len(approved) > MAX_ITEMS or len(measured) > MAX_ITEMS:
        f.add("distribution.missing_evidence")
    binding = None
    if not f:
        binding = digest({"release_ref": approval["release_ref"],
                          "source_commit": approval["source_commit"],
                          "arch": approval["arch"], "archive": a_arc,
                          "members": sorted((p, m["type"], m["mode"], m["size"], m["sha256"])
                                            for p, m in measured.items())})
    return _result(f, binding, len(origins), approved if not f else None)


def _result(findings, binding, origins, approved=None):
    ok = not findings
    out = {"ok": ok, "reasons": list(findings.codes), "may_invoke": ok,
           "trust_origins": origins, "binding": binding,
           "runtime_verified": False, "pin_approved": False}
    if ok:
        out["sha256"] = {role: approved[path]["sha256"] for role, path in ROLES.items()}
    return out


def invocation_allowed(result, purpose):
    """Only a matching distribution may run, and never for cleanup."""
    return (type(result) is dict and result.get("ok") is True
            and result.get("may_invoke") is True and purpose in PURPOSES)
