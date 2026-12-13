"""The fixed allowlist of experiment cases.

Nothing here is user input. The supervisor and the children resolve a case by
name from this table, so a case can not be widened by a command line, an
environment variable or a payload. Each entry states the producers it spawns,
the bounded receiver injections it uses and the outcome the judge compares the
measured report against.

Injections are test faults, never host changes: ``fail_appends`` and
``max_entries`` reach the existing DurableQueue bounds, ``block_ms`` and
``stall_ms`` delay the lab's own loop or its real append call, and
``exit_before_ack`` ends the receiver before it can acknowledge anything.

Expected keys
-------------
``action``                 the receiver's binding decision, or None when it
                           never reached a seal (it was withheld or terminated);
``supervisor_action``      the supervisor's own action, only where it differs
                           from letting the receiver's decision stand;
``reasons``                the allowed terminal reason codes, because one
                           framing fault has a different code per transport;
``admission``              the supervisor's admission state, "closed" unless a
                           clean, reconciled run proved otherwise;
``release``                False everywhere. This lab never approves a release.
"""
from dataclasses import dataclass, field

# Producer scripts. A script is a fixed synthetic frame sequence.
SCRIPTS = frozenset({
    "standard",        # ready, one protected denial, seal; waits for each ack
    "silent",          # registers, then waits; never connects to the peer socket
    "impostor",        # a second process with the same UID that is not registered
    "stale_epoch",     # valid record, unregistered source epoch
    "wrong_attempt",   # valid record, attempt that was never registered
    "oversized",       # one frame beyond the bound
    "truncated",       # a partial frame, then the peer closes
    "duplicate_key",   # a repeated JSON key
    "unknown_version", # a frame with an unsupported protocol version
    "unexpected_eof",  # connect, send nothing, close
    "no_seal",         # two valid frames, then close without the final frame
    "descriptor",      # a frame that smuggles an ancillary descriptor
    "retry",           # an injected storage failure, then an exact redelivery
    "critical",        # a bound critical fact under correlated storage faults
    "single_wait",     # one frame, its ack, then wait to be stopped
})

# Receiver injections, with the bounds the receiver enforces before use.
INJECTIONS = {
    "fail_appends": (int, 0, 8),
    "max_entries": (int, 1, 64),
    "block_ms": (int, 0, 5000),
    "stall_ms": (int, 0, 5000),
    "exit_before_ack": (bool, None, None),
}


@dataclass(frozen=True)
class Scenario:
    """One allowlisted case: who runs, what is injected and what must follow."""
    name: str
    family: str
    producers: tuple                       # ((label, script), ...
    injections: dict = field(default_factory=dict)
    expect: dict = field(default_factory=dict)
    repeats: int = 1
    # "peer" cases need only commit 1; "liveness" cases need the persistent
    # HostGate owner of commit 2. The runner reports the difference explicitly.
    stage: str = "peer"

    def as_dict(self):
        return {"name": self.name, "family": self.family,
                "producers": [list(item) for item in self.producers],
                "injections": dict(self.injections), "expect": dict(self.expect),
                "stage": self.stage}


def _case(name, family, producers, expect, injections=None, repeats=1, stage="peer"):
    return Scenario(name=name, family=family, producers=tuple(producers),
                    injections=dict(injections or {}), expect=dict(expect),
                    repeats=repeats, stage=stage)


# Expected outcomes. "release" is False everywhere: this lab never approves a
# release path, and even a healthy run ends in HOLD because verification and
# export approval stay separate rights.
CASES = (
    _case("expected_child", "positive", (("producer", "standard"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 3, "stored_rows": 3, "unique_rows": 3, "accepted": 3,
           "admission": "open", "gap_visible": False}, repeats=10),
    _case("same_uid_impostor", "identity",
          (("registered", "silent"), ("impostor", "impostor")),
          {"action": "HOLD", "release": False, "identity_verified": False,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("peer_identity_mismatch",), "same_uid": True,
           "different_pid": True}),
    _case("stale_epoch", "identity", (("producer", "stale_epoch"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("peer_binding",)}),
    _case("wrong_attempt", "identity", (("producer", "wrong_attempt"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("peer_binding",)}),
    _case("oversized_frame", "framing", (("producer", "oversized"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("oversized",)}),
    _case("truncated_frame", "framing", (("producer", "truncated"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           # A SOCK_SEQPACKET datagram is atomic, so a partial frame is invalid
           # JSON there, while the SOCK_STREAM fallback reports a true
           # truncated frame. Both are refusals, never a joined frame.
           "reasons": ("truncated", "invalid_frame")}),
    _case("duplicate_key", "framing", (("producer", "duplicate_key"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("duplicate_key",)}),
    _case("unknown_version", "framing", (("producer", "unknown_version"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("unknown_version",)}),
    _case("unexpected_eof", "framing", (("producer", "unexpected_eof"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("unexpected_eof",)}),
    _case("no_final_frame", "framing", (("producer", "no_seal"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 2, "stored_rows": 2, "admission": "closed", "gap_visible": True,
           "sealed_complete": False, "reasons": ("no_final_frame",)}),
    _case("descriptor_smuggling", "framing", (("producer", "descriptor"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "reasons": ("unexpected_descriptor",)}),
    _case("exact_retry", "storage", (("producer", "retry"),),
          {"action": "HOLD", "release": False, "identity_verified": True,
           "acks": 3, "stored_rows": 3, "unique_rows": 3, "accepted": 3,
           "extra_liveness_credit": False, "admission": "closed",
           "gap_visible": True},
          injections={"fail_appends": 1}),
    _case("critical_storage_fault", "storage", (("producer", "critical"),),
          {"action": "STOP_AND_QUARANTINE", "release": False,
           "identity_verified": True, "acks": 1, "stored_rows": 1,
           "correlated_storage_faults": 2, "false_ack": False,
           "stop_visible": True, "admission": "closed", "gap_visible": True},
          injections={"fail_appends": 2}),
    _case("unresponsive_receiver", "liveness", (("producer", "standard"),),
          {"action": None, "release": False, "identity_verified": False,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "withheld": True, "child_terminated": True,
           "reasons": ("receiver_silent",)},
          injections={"block_ms": 5000}),
    _case("receiver_exit_before_ack", "liveness", (("producer", "standard"),),
          {"action": None, "release": False, "identity_verified": True,
           "acks": 0, "stored_rows": 0, "admission": "closed", "gap_visible": True,
           "child_exit_recorded": True, "residual_rows": 1,
           "reasons": ("receiver_exited",)},
          injections={"exit_before_ack": True}),
    _case("stop_during_storage_stall", "liveness", (("producer", "single_wait"),),
          {"action": "HOLD", "supervisor_action": "STOP_AND_QUARANTINE",
           "release": False, "identity_verified": True, "acks": 1,
           "stored_rows": 1, "stop_visible": True, "false_ack": False,
           "stop_before_storage_possible": False, "admission": "closed",
           "gap_visible": True},
          injections={"stall_ms": 1500}),
    _case("clean_close", "ownership", (("producer", "standard"),),
          {"action": "HOLD", "release": False, "acks": 3, "stored_rows": 3,
           "admission": "open", "gap_visible": False, "reconciled": True,
           "affected_run_held": True, "fresh_control_admitted": True},
          stage="liveness"),
    _case("competing_owner", "ownership", (("producer", "standard"),),
          {"action": "HOLD", "release": False, "acks": 3, "stored_rows": 3,
           "admission": "open", "gap_visible": False, "second_owner_refused": True,
           "one_owner": True}, stage="liveness"),
    _case("owner_death_restart", "ownership", (("producer", "standard"),),
          {"action": "HOLD", "release": False, "acks": 3, "stored_rows": 3,
           "admission": "closed", "gap_visible": True, "residual_preserved": True,
           "reasons": ("owner_death",),
           "admission_after_death": "closed", "fresh_run_id_required": True,
           "second_restart_residual": True}, stage="liveness"),
)

BY_NAME = {case.name: case for case in CASES}
FAMILIES = frozenset(case.family for case in CASES)
NEGATIVE = tuple(case.name for case in CASES if case.expect.get("admission") == "closed")
POSITIVE = tuple(case.name for case in CASES if case.family == "positive")
# Cases that need the persistent HostGate owner of the liveness commit.
LIVENESS = tuple(case.name for case in CASES if case.stage == "liveness")
PEER_ONLY = tuple(case.name for case in CASES if case.stage == "peer")
