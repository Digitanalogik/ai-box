"""Connector, declared descriptor transfer and event producer as separate roles.

Pure synthetic model. The reviewed source references in reviews/w02-vm0a
say that, at the pinned gVisor commit, the pod-init sink setup connects and
handshakes before the sandbox process exists, and the descriptor is donated
to the sandbox later. The peer credentials of the connection therefore name
the connector. The process that sends data frames is a different, later
process. A bare PID, a single peer record or a value the process reports
about itself cannot tell the two apart.

A process identity here is the lifetime triple boot_id, pid and start_ticks,
plus uid and executable digest, all measured by the controller. Two results
are kept apart:

  check_prestart   before the workload starts: the connector (approved runsc),
                   the handshake, the sandbox process (approved sentry), the
                   declared transfer from one to the other and no data frames.
  check_poststart  after the workload starts: the first data frame's sender,
                   seen through per-message credentials, must be that sandbox
                   process with the same lifetime. A data frame can only
                   follow the start.

The sentry check is never replaced by a runsc check. Nothing here measures a
real process. The legacy single-peer startup fixture stays test data.
The sender timestamp is the frame receive observation. An earlier
lookup is insufficient. Results use specific role diagnostics alongside general labels.
"""
from lab.vm0.reasons import REASONS, Findings
from lab.vm0.strict import HEX64, TOKEN, has_keys, is_int, is_text

IDENTITY = ("boot_id", "pid", "start_ticks", "uid", "exe_sha256", "t_ns")
LIFETIME = ("boot_id", "pid", "start_ticks")
EXPECT = ("boot_id", "uid", "runtime_id", "connector_sha256", "producer_sha256")
PRESTART = ("source", "runtime_id", "connector", "handshake", "sandbox", "transfer",
            "frames_before_start", "workload_started")
POSTSTART = ("source", "runtime_id", "start_t_ns", "first_frame", "frames")
TRANSFER = ("declared", "from", "to", "t_ns")
MAX_PID = 1 << 22                     # Linux pid_max upper bound
INVARIANTS = {"runtime_verified": False, "live_verified": False, "advance": False,
              "release_enabled": False, "completeness": "UNPROVEN"}


def _identity_ok(p):
    return (has_keys(p, IDENTITY) and is_text(p["boot_id"], TOKEN) and is_int(p["pid"], 1, MAX_PID)
            and is_int(p["start_ticks"], 1) and is_int(p["uid"], 0, (1 << 32) - 1)
            and is_text(p["exe_sha256"], HEX64, 64) and is_int(p["t_ns"], 1))


def _lifetime(p):
    return tuple(p[k] for k in LIFETIME)


def _same_lifetime(a, b):
    return all(type(a[k]) is type(b[k]) and a[k] == b[k] for k in LIFETIME)


def _expect_ok(e):
    return (has_keys(e, EXPECT) and is_text(e["boot_id"], TOKEN) and is_int(e["uid"], 0, (1 << 32) - 1)
            and is_text(e["runtime_id"], HEX64, 64) and is_text(e["connector_sha256"], HEX64, 64)
            and is_text(e["producer_sha256"], HEX64, 64)
            and e["connector_sha256"] != e["producer_sha256"])


def _matches(p, e, exe):
    return (p["boot_id"] == e["boot_id"] and type(p["uid"]) is int and p["uid"] == e["uid"]
            and p["exe_sha256"] == e[exe])


def _result(status, f, checks):
    out = {"status": status, "reasons": list(f.codes), "checks": checks}
    out.update(INVARIANTS)
    return out


def check_prestart(obs, expect):
    """BOUND only when connector, transfer and sandbox process are separately proven."""
    f = Findings()
    checks = {"source": False, "connector": False, "handshake": False, "producer_process": False,
              "distinct": False, "transfer": False, "quiet_before_start": False}
    if not _expect_ok(expect) or not has_keys(obs, PRESTART):
        f.add("startup.missing_evidence")
        return _result("INCONCLUSIVE", f, checks)
    if obs["source"] != "controller":
        f.add("lifecycle.untrusted_source")          # a self-report is not an observation
        return _result("BLOCKED", f, checks)
    checks["source"] = True
    if obs["runtime_id"] != expect["runtime_id"]:
        f.add("lifecycle.contradictory")             # a record from another sandbox or attempt
    conn, box, hs, tr = obs["connector"], obs["sandbox"], obs["handshake"], obs["transfer"]
    if not _identity_ok(conn):
        f.add("startup.no_connection")
    elif not _matches(conn, expect, "connector_sha256"):
        f.add("startup.peer_unbound")
    else:
        checks["connector"] = True
    if not has_keys(hs, ("version", "t_ns")) or not is_int(hs["t_ns"], 1):
        f.add("startup.handshake")
    elif not (type(hs["version"]) is int and hs["version"] == 1) or (
            checks["connector"] and hs["t_ns"] < conn["t_ns"]):
        f.add("startup.handshake")
    else:
        checks["handshake"] = True
    if box is None:
        if checks["connector"]:
            f.add("roles.connector_only")
        f.add("startup.missing_evidence")
    elif not _identity_ok(box) or not _matches(box, expect, "producer_sha256"):
        f.add("startup.peer_unbound")               # the sentry, not another runsc
    else:
        checks["producer_process"] = True
    if checks["connector"] and checks["producer_process"]:
        if conn["pid"] == box["pid"]:
            f.add("startup.peer_unbound")           # one process cannot hold both roles here
        elif checks["handshake"] and box["t_ns"] <= hs["t_ns"]:
            f.add("lifecycle.out_of_order")         # the source orders handshake before the sandbox
        else:
            checks["distinct"] = True
    if tr is None:
        f.add("startup.missing_evidence")
    elif (not has_keys(tr, TRANSFER) or tr["declared"] is not True or not is_int(tr["t_ns"], 1)
          or not has_keys(tr["from"], LIFETIME) or not has_keys(tr["to"], LIFETIME)):
        f.add("startup.peer_unbound")               # an undeclared or malformed handoff
    elif checks["distinct"] and (not _same_lifetime(tr["from"], conn) or not _same_lifetime(tr["to"], box)
                                 or tr["t_ns"] < box["t_ns"]):
        f.add("startup.peer_unbound")               # a handoff to or from someone else
    elif checks["distinct"]:
        checks["transfer"] = True
    if tr is not None and not checks["transfer"]:
        f.add("roles.transfer_unbound")
    if obs["frames_before_start"] != 0 or type(obs["frames_before_start"]) is not int \
            or obs["workload_started"] is not False:
        f.add("lifecycle.out_of_order")
        if is_int(obs["frames_before_start"], 1):
            f.add("roles.data_before_start")
    else:
        checks["quiet_before_start"] = True
    if all(checks.values()) and not f:
        return _result("BOUND", f, checks)
    missing = {"startup.missing_evidence", "startup.no_connection", "roles.connector_only"}
    return _result("INCONCLUSIVE" if set(f.codes) <= missing else "BLOCKED", f, checks)


def check_poststart(obs, prestart_obs, expect):
    """ATTRIBUTED only when the first data frame came from the bound sandbox process.

    The pre-start record is verified again here; a status passed in by a caller
    is never trusted.
    """
    f = Findings()
    checks = {"prestart": False, "sender_observed": False, "after_start": False,
              "not_connector": False, "same_lifetime": False, "producer_binary": False}
    if check_prestart(prestart_obs, expect)["status"] != "BOUND":
        f.add("pair.startup_blocked")
        return _result("BLOCKED", f, checks)
    checks["prestart"] = True
    if not has_keys(obs, POSTSTART) or not is_int(obs["start_t_ns"], 1):
        f.add("startup.missing_evidence")
        return _result("INCONCLUSIVE", f, checks)
    if obs["source"] != "controller":
        f.add("lifecycle.untrusted_source")
        return _result("BLOCKED", f, checks)
    if obs["runtime_id"] != expect["runtime_id"] or obs["runtime_id"] != prestart_obs["runtime_id"]:
        f.add("lifecycle.contradictory")
    frame = obs["first_frame"]
    if frame is None or not has_keys(frame, ("t_ns", "sender")) or not _identity_ok(frame["sender"]) \
            or not is_int(obs["frames"], 1):
        status = "BLOCKED" if f else "INCONCLUSIVE"
        f.add("startup.missing_evidence")
        f.add("roles.sender_missing")
        return _result(status,
                       f, checks)
    checks["sender_observed"] = True
    sender, conn, box = frame["sender"], prestart_obs["connector"], prestart_obs["sandbox"]
    if is_int(frame["t_ns"], 1) and frame["t_ns"] <= obs["start_t_ns"]:
        f.add("roles.data_before_start")
    if not is_int(frame["t_ns"], 1) or sender["t_ns"] != frame["t_ns"] \
            or frame["t_ns"] <= obs["start_t_ns"] \
            or obs["start_t_ns"] <= prestart_obs["transfer"]["t_ns"]:
        f.add("lifecycle.out_of_order")             # data only after the workload start
    else:
        checks["after_start"] = True
    if _same_lifetime(sender, conn):
        f.add("startup.peer_unbound")               # the connector alone is not the producer
    else:
        checks["not_connector"] = True
    if not _same_lifetime(sender, box):
        f.add("startup.peer_unbound")
        if sender["pid"] == box["pid"]:
            f.add("roles.pid_reused")
        else:
            f.add("roles.sender_mismatch")
    else:
        checks["same_lifetime"] = True
    if not _matches(sender, expect, "producer_sha256"):
        f.add("roles.sender_mismatch")
        f.add("startup.peer_unbound")
    else:
        checks["producer_binary"] = True
    if all(checks.values()) and not f:
        return _result("ATTRIBUTED", f, checks)
    return _result("BLOCKED", f, checks)


def from_legacy_peer(peer):
    """The single-peer startup fixture cannot separate the roles. Never evidence."""
    f = Findings()
    f.add("startup.missing_evidence")
    return _result("INCONCLUSIVE", f, {"roles_separable": False})


SUMMARY_CHECKS = (
    "source", "connector", "handshake", "producer_process", "distinct", "transfer",
    "quiet_before_start", "prestart", "sender_observed", "after_start", "not_connector",
    "same_lifetime", "producer_binary", "roles_separable")
SUMMARY_STATUS = ("BOUND", "ATTRIBUTED", "BLOCKED", "INCONCLUSIVE")


def summarize(result):
    """Allowlisted view: status, boolean checks and registered reasons only."""
    r = result if type(result) is dict else {}
    checks = r.get("checks") if type(r.get("checks")) is dict else {}
    return {"status": r.get("status") if r.get("status") in SUMMARY_STATUS else "REDACTED",
            "checks": {k: checks[k] for k in SUMMARY_CHECKS if type(checks.get(k)) is bool},
            "reasons": [c for c in (r.get("reasons") if type(r.get("reasons")) is list else [])[:16]
                        if type(c) is str and c in REASONS],
            **INVARIANTS}
