"""Monitored startup and negative controls as data checks. Pure; no runtime.

A sandbox may start its workload only after the controller has seen the
exact reviewed session, one remote sink, one connection from the approved
sentry, the registered version and zero counters. A failing negative
control counts only with the intended cause and proof that no workload ran.

gVisor 45c1d7d9be43d6c6f93656c5abe3b507d6073f59, pkg/sentry/seccheck/config.go
L49-L55 and L79-L81: ignore_missing and ignore_setup_error can turn setup
errors into warnings. Both must stay off.
"""
from pathlib import Path
import re

from controller.policy import parse
from lab.vm0.reasons import Findings
from lab.vm0.strict import HEX64, MAX_INT, has_keys, is_int, is_list, is_text

TEMPLATE = Path(__file__).with_name("session.template.json")
TRUNCATE, FTRUNCATE = 76, 77                      # x86-64 raw sysno points
ENDPOINT = re.compile(r"/run/vm0a/[a-z0-9][a-z0-9-]{0,47}/sink")
ENV_ALLOW = ("PATH",)
# Symbolic profile tokens only. These values are not an executable argv.
REQUIRED_FLAGS = ("--network=none", "--sidecar-release-enforcement-policy=ALWAYS", "--pod-init-config")
VERSION = re.compile(r"runsc version (release-[0-9]{8}\.[0-9]+)\nspec: ([0-9][0-9A-Za-z.+-]*)\n")

STARTUP = ("source", "invocation", "session", "create", "state", "version_text",
           "listener", "trace_list", "counters", "workload_started")
COUNTERS = ("frames_total", "dropped_oob", "dropped_hdr", "invalid", "truncated")


def expected_session(endpoint):
    """The reviewed x86-64 session for one controller-assigned endpoint."""
    if not is_text(endpoint, ENDPOINT):
        raise ValueError("endpoint")
    text = (TEMPLATE.read_text().replace("@TRUNCATE@", str(TRUNCATE))
            .replace("@FTRUNCATE@", str(FTRUNCATE)).replace("@ENDPOINT@", endpoint))
    return parse(text)


def _one_session(trace, name):
    """(status code or None, dropped) for exactly one named session and remote sink."""
    if not has_keys(trace, ("parsed", "sessions")) or trace["parsed"] is not True:
        return "startup.missing_evidence", None
    sessions = trace["sessions"]
    if not is_list(sessions, 8):
        return "startup.missing_evidence", None
    if not sessions:
        return "startup.session_missing", None
    if len(sessions) != 1 or not has_keys(sessions[0], ("name", "sinks")) or sessions[0]["name"] != name:
        return "startup.session_ambiguous", None
    sinks = sessions[0]["sinks"]
    if (not is_list(sinks, 8) or len(sinks) != 1 or not has_keys(sinks[0], ("name", "dropped"))
            or sinks[0]["name"] != "remote" or not is_int(sinks[0]["dropped"])):
        return "startup.sink_mismatch", None
    return None, sinks[0]["dropped"]


def check_startup(obs, expect):
    """READY only when every startup fact matches the controller's expectation.

    expect: runtime_id, endpoint, epoch, version_text, sentry_sha256.
    """
    f = Findings()
    if not has_keys(obs, STARTUP) or obs["source"] != "controller":
        f.add("startup.missing_evidence")
        return {"status": "BLOCKED", "reasons": list(f.codes)}
    inv = obs["invocation"]
    if not has_keys(inv, ("env", "flags")) or not is_list(inv["env"], 16) or not is_list(inv["flags"], 32):
        f.add("startup.missing_evidence")
    else:
        if not all(type(x) is str for x in inv["env"]) or sorted(inv["env"]) != sorted(ENV_ALLOW):
            f.add("startup.env_override")
        flags = inv["flags"]
        if (not all(is_text(x) for x in flags)
                or sorted(flags) != sorted(REQUIRED_FLAGS)):
            f.add("startup.flag_missing")
    try:
        reviewed = expected_session(expect["endpoint"])
    except (KeyError, ValueError):
        reviewed = None
    session = obs["session"]
    trace_session = session.get("trace_session") if type(session) is dict else None
    if (reviewed is None or session != reviewed or type(trace_session) is not dict
            or trace_session.get("ignore_missing", False) is not False
            or any(s.get("ignore_setup_error", False) is not False
                   for s in trace_session.get("sinks", []) if type(s) is dict)):
        f.add("startup.session_config_mismatch")
    if not has_keys(obs["create"], ("rc",)) or obs["create"]["rc"] != 0 or type(obs["create"]["rc"]) is not int:
        f.add("startup.create_failed")
    state = obs["state"]
    if (not has_keys(state, ("id", "status")) or state["status"] != "created"
            or not is_text(expect.get("runtime_id"), HEX64, 64) or state["id"] != expect["runtime_id"]):
        f.add("startup.state_mismatch")
    if (not is_text(obs["version_text"], VERSION, 128) or VERSION.fullmatch(obs["version_text"]) is None
            or obs["version_text"] != expect.get("version_text")):
        f.add("startup.version_mismatch")
    lst = obs["listener"]
    keys = ("endpoint", "bound_by", "connections", "handshake_version", "epoch", "peer")
    if not has_keys(lst, keys):
        f.add("startup.missing_evidence")
    else:
        if lst["endpoint"] != expect.get("endpoint") or lst["bound_by"] != "controller":
            f.add("startup.listener_mismatch")
        if not is_int(lst["connections"], 0, 64) or lst["connections"] == 0:
            f.add("startup.no_connection")
        elif lst["connections"] != 1:
            f.add("startup.extra_connection")
        if lst["handshake_version"] != 1 or type(lst["handshake_version"]) is not int:
            f.add("startup.handshake")
        if not is_int(lst["epoch"], 1) or lst["epoch"] != expect.get("epoch"):
            f.add("startup.listener_mismatch")
        peer = lst["peer"]
        if (not has_keys(peer, ("uid", "exe_sha256")) or peer["uid"] != 0 or type(peer["uid"]) is not int
                or not is_text(peer["exe_sha256"], HEX64, 64)
                or peer["exe_sha256"] != expect.get("sentry_sha256")):
            f.add("startup.peer_unbound")
    code, dropped = _one_session(obs["trace_list"], "Default")
    if code:
        f.add(code)
    elif dropped != 0:
        f.add("startup.counters_nonzero")
    counters = obs["counters"]
    if not has_keys(counters, COUNTERS) or not all(is_int(counters[k], 0, MAX_INT) for k in COUNTERS):
        f.add("startup.missing_evidence")
    elif any(counters[k] for k in COUNTERS):
        f.add("startup.counters_nonzero")
    if obs["workload_started"] is not False:
        f.add("startup.workload_already_started")
    return {"status": "BLOCKED" if f else "READY", "reasons": list(f.codes)}


# Intended causes per control. unknown_point is a source-confirmed warning
# path, so the controller itself must see the absent session and not start.
CONTROLS = {"missing_listener": ("sink_connect_refused",),
            "unknown_point": ("session_absent", "unknown_point_rejected")}
CONTROL = ("control", "create", "trace_list", "start_issued", "state_after",
           "frames_total", "warnings")


def check_negative_control(obs):
    """HELD only with the intended cause and positive proof of no workload."""
    f = Findings()
    known = type(obs) is dict and type(obs.get("control")) is str and obs["control"] in CONTROLS
    if not known or not has_keys(obs, CONTROL):
        f.add("control.missing_result" if known else "control.unknown_control")
        return {"status": "INCONCLUSIVE", "reasons": list(f.codes)}
    create = obs["create"]
    if not has_keys(create, ("rc", "cause")) or not is_int(create["rc"], 0, 255):
        f.add("control.missing_result")
        return {"status": "INCONCLUSIVE", "reasons": list(f.codes)}
    intended = CONTROLS[obs["control"]]
    cause = create["cause"] if type(create["cause"]) is str else None
    if obs["control"] == "unknown_point" and create["rc"] == 0:
        # The source accepts the session with a warning. Only an observed
        # absent session that stopped the controller is the intended cause.
        trace = obs["trace_list"]
        if (not has_keys(trace, ("parsed", "sessions")) or trace["parsed"] is not True
                or not is_list(trace["sessions"], 8)):
            f.add("control.missing_result")
            cause = None
        elif cause == "created":
            cause = "session_absent" if trace["sessions"] == [] else "session_present"
        else:
            f.add("control.wrong_cause")
    if create["rc"] == 0 and obs["control"] == "missing_listener":
        f.add("control.wrong_cause")
    elif cause not in intended and "control.missing_result" not in f:
        f.add("control.wrong_cause")
    started = (obs["start_issued"] is not False or obs["frames_total"] != 0
               or type(obs["frames_total"]) is not int)
    state = obs["state_after"]
    state_known = has_keys(state, ("exists", "status")) and type(state["exists"]) is bool
    if state_known:
        if state["exists"] and state["status"] != "created":
            started = True                 # "stopped" also means it ran
        if state["exists"] is not (create["rc"] == 0) or (
                not state["exists"] and state["status"] != "absent"):
            f.add("control.no_workload_unproven")
    if not is_list(obs["warnings"], 16):
        f.add("control.missing_result")
    if started:
        f.add("control.workload_started")
        if obs["control"] == "unknown_point" and obs["warnings"]:
            f.add("control.warning_only")
    elif not state_known:
        f.add("control.no_workload_unproven")
    if not f:
        return {"status": "HELD", "reasons": []}
    status = "FAILED" if {"control.wrong_cause", "control.workload_started"} & set(f.codes) else "INCONCLUSIVE"
    return {"status": status, "reasons": list(f.codes)}
