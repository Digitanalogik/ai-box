"""Evidence that the guest lost its internet path but kept management.

The planned cut counts only with a positive control before it, the
hypervisor's own link and forwarding evidence for both address families,
a healthy and separate management channel afterwards and a negative probe
whose failure has one meaning. Transport exit 255, a missing tool, DNS or
TLS failures and timeouts say nothing about the network path.
"""
from lab.vm0.reasons import Findings
from lab.vm0.strict import FINGERPRINT, MAC, UUID, has_keys, is_int, is_list, is_text

FAMILIES = ("ipv4", "ipv6")
UNREACHABLE = ("ENETUNREACH", "EHOSTUNREACH")
NEGATIVE_CODES = {"missing_tool": "isolation.missing_tool", "dns_error": "isolation.dns_error",
                  "tls_error": "isolation.tls_error"}
PROBE = ("family", "target", "transport_rc", "result")


def _probes(items, f):
    """family -> probe, or None when the list is malformed or ambiguous."""
    if not is_list(items, 4):
        f.add("isolation.missing_evidence")
        return None
    out = {}
    for p in items:
        if not has_keys(p, PROBE) or p["family"] not in FAMILIES or p["family"] in out:
            f.add("isolation.missing_evidence")
            return None
        out[p["family"]] = p
    for family in FAMILIES:
        if family not in out:
            f.add("isolation.family_missing")
    return out


def check(obs, expect):
    """ISOLATED, FAILED or INCONCLUSIVE. expect: id, inet_mac, mgmt_mac, host_key_fp."""
    f = Findings()
    keys = ("seq", "stage", "source", "id", "before", "cut", "after")
    if not has_keys(obs, keys) or obs["stage"] != "isolation":
        f.add("isolation.missing_evidence")
        return _status(f)
    if obs["source"] != "controller":
        f.add("isolation.untrusted_source")
    if not is_text(obs["id"], UUID, 36) or obs["id"] != expect.get("id"):
        f.add("isolation.missing_evidence")
    inet, mgmt = expect.get("inet_mac"), expect.get("mgmt_mac")
    if not is_text(inet, MAC, 17) or not is_text(mgmt, MAC, 17) or inet == mgmt:
        f.add("isolation.channel_not_separate")

    before = _probes(obs["before"]["probes"] if has_keys(obs["before"], ("probes",)) else None, f)
    if before is not None:
        for family, p in before.items():
            if not (p["target"] == "literal" and p["transport_rc"] == 0
                    and type(p["transport_rc"]) is int and p["result"] == "connected"):
                f.add("isolation.no_positive_control")

    cut = obs["cut"]
    if not has_keys(cut, ("source", "mac", "rc", "link")):
        f.add("isolation.missing_evidence")
    elif cut["source"] != "host":
        f.add("isolation.untrusted_source")
    elif cut["mac"] != inet or cut["rc"] != 0 or type(cut["rc"]) is not int or cut["link"] != "down":
        f.add("isolation.link_not_down")

    after = obs["after"]
    if not has_keys(after, ("management", "host", "probes")):
        f.add("isolation.missing_evidence")
        return _status(f)
    m = after["management"]
    if not has_keys(m, ("transport_rc", "host_key_fp", "mac")):
        f.add("isolation.missing_evidence")
    else:
        if (m["transport_rc"] != 0 or type(m["transport_rc"]) is not int
                or not is_text(m["host_key_fp"], FINGERPRINT, 50)
                or m["host_key_fp"] != expect.get("host_key_fp")):
            f.add("isolation.management_unhealthy")
        if m["mac"] != mgmt or m["mac"] == inet:
            f.add("isolation.channel_not_separate")
    host = after["host"]
    link_down = False
    if not has_keys(host, ("source", "mac", "link", "paths")):
        f.add("isolation.missing_evidence")
    elif host["source"] != "host":
        f.add("isolation.untrusted_source")
    else:
        if host["mac"] != inet or host["link"] != "down":
            f.add("isolation.link_not_down")
        else:
            link_down = True
        paths = host["paths"]
        if not has_keys(paths, FAMILIES):
            f.add("isolation.missing_evidence")
        for family in FAMILIES:
            path = paths.get(family) if type(paths) is dict else None
            if not has_keys(path, ("forwarding",)) or type(path["forwarding"]) is not bool:
                f.add("isolation.family_missing")
            elif path["forwarding"]:
                f.add("isolation.route_present")
    probes = _probes(after["probes"], f)
    for family, p in (probes or {}).items():
        if p["target"] != "literal":
            f.add("isolation.name_target")
        if type(p["transport_rc"]) is not int or not is_int(p["transport_rc"], 0, 255):
            f.add("isolation.missing_evidence")
        elif p["transport_rc"] != 0:
            f.add("isolation.transport_error")
        elif p["result"] == "connected":
            f.add("isolation.still_connected")
            if link_down:
                f.add("isolation.contradictory")
        elif type(p["result"]) is str and p["result"] in NEGATIVE_CODES:
            f.add(NEGATIVE_CODES[p["result"]])
        elif p["result"] not in UNREACHABLE:
            f.add("isolation.ambiguous_negative")
    return _status(f)


def _status(f):
    if not f:
        status = "ISOLATED"
    elif {"isolation.still_connected", "isolation.route_present", "isolation.contradictory"} & set(f.codes):
        status = "FAILED"
    else:
        status = "INCONCLUSIVE"
    return {"status": status, "reasons": list(f.codes)}
