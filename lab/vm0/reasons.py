"""Fixed reason vocabulary for VM-0a. Only these codes may leave a check.

Input text never becomes a reason. A summary can therefore carry reasons
without carrying paths, arguments, error messages or guest data.
"""

REASONS = {
    # Diagnostic details only. No raw fields or authority to act.
    "bound.plan_missing": "no reservation was supplied",
    "bound.plan_mismatch": "invalid reservation or evidence outside the reservation",
    "bound.receipt_mismatch": "missing, malformed or inconsistent acquisition receipt",
    "bound.window_unbound": "private window or window receipt is not uniquely bound",
    "bound.collection_unauthorized": "collection lacks a valid prior gate",
    "roles.connector_only": "only the connector was observed",
    "roles.sender_mismatch": "the observed sender differs from the reserved producer",
    "roles.pid_reused": "same PID with a different process lifetime",
    "roles.transfer_unbound": "transfer between the two process lifetimes is not proven",
    "roles.sender_missing": "per-message sender evidence is absent or malformed",
    "roles.data_before_start": "data recorded before or at the controlled start",
    # Ownership/2 codes supplement existing diagnostics. No live authority.
    "ownership.observer_unbound": "the observer or channel differs from the reserved source",
    "ownership.challenge_stale": "evidence is stale or belongs to a different challenge",
    "ownership.clock_ambiguous": "the time domain or strict order cannot be established",
    "ownership.replayed": "the attempt already has a challenge or terminal decision",
    "ownership.ledger_uncertain": "the journal and independent anchor do not verify",
    "ownership.consumed": "the read authorization has already been consumed",
    "ownership.copy_ambiguous": "the copy outcome is missing or incomplete",
    "ownership.copy_unbound": "the receipt or request does not match the authorized copy",
    # Attempt framing and lifecycle order
    "lifecycle.bad_header": "attempt header is missing, malformed or over its bounds",
    "lifecycle.dataset_unsupported": "only a synthetic dataset is accepted by this offline version",
    "lifecycle.platform_unsupported": "only Linux x86-64 is supported",
    "lifecycle.unexpected_field": "an observation carries a field outside its schema",
    "lifecycle.missing_evidence": "a required lifecycle field is missing or has the wrong type",
    "lifecycle.untrusted_source": "a lifecycle fact came from a source that may not assert it",
    "lifecycle.too_many_observations": "the attempt exceeds the observation bound",
    "lifecycle.unknown_stage": "an observation names an unknown stage",
    "lifecycle.duplicate_seq": "observation sequence numbers repeat or go backwards",
    "lifecycle.out_of_order": "an observation does not follow the fixed lifecycle order",
    "lifecycle.unsafe_transition": "work continued after a blocking result",
    "lifecycle.duplicate_id": "an identifier is reused inside the attempt",
    "lifecycle.name_reused": "the planned resource name was used before",
    "lifecycle.preexisting": "a resource with the planned name already exists",
    "lifecycle.lookup_unknown": "the absence lookup was not definitive",
    "lifecycle.contradictory": "two observations of the same fact disagree",
    "lifecycle.launch_collision": "creation reported a name collision",
    "lifecycle.launch_failed": "creation failed",
    "lifecycle.creation_interrupted": "creation has no definitive result",
    "lifecycle.id_reused": "the immutable resource ID was seen before",
    "lifecycle.id_changed": "the immutable resource ID changed",
    "lifecycle.owner_mismatch": "the created resource does not carry this attempt's owner nonce",
    "lifecycle.owner_changed": "the owner nonce changed after creation",
    "lifecycle.disk_not_owned": "a disk is not provably owned by this attempt",
    "lifecycle.base_writable": "the shared base image is writable or attributed to the attempt",
    "lifecycle.management_unhealthy": "the management channel is not healthy",
    "lifecycle.host_key_mismatch": "the management host key differs from the pinned key",
    "lifecycle.identity_mismatch": "the guest identity does not match the created resource",
    "lifecycle.isolation_unproven": "network isolation is not proven",
    "lifecycle.preflight_failed": "distribution, version or metadata preflight failed",
    "lifecycle.case_failed": "a fixed case did not produce valid evidence",
    "lifecycle.case_missing": "a fixed case is missing or repeated",
    "lifecycle.collection_transport_error": "collection transport failed",
    "lifecycle.collection_mismatch": "collected bytes differ from the guest-side manifest",
    "lifecycle.collection_extracted": "a guest archive was extracted",
    "lifecycle.preservation_incomplete": "preservation does not cover every observation",
    "lifecycle.deletion_recorded": "a deletion or stop of a resource was recorded",
    # Network isolation
    "isolation.missing_evidence": "isolation evidence is missing or malformed",
    "isolation.untrusted_source": "isolation evidence came from an untrusted source",
    "isolation.no_positive_control": "no successful connectivity control before the cut",
    "isolation.transport_error": "the management transport failed, so the probe result is unknown",
    "isolation.missing_tool": "the probe tool was missing",
    "isolation.dns_error": "the probe failed on name resolution",
    "isolation.tls_error": "the probe failed on TLS",
    "isolation.name_target": "the probe used a name instead of a literal address",
    "isolation.ambiguous_negative": "the negative result is ambiguous",
    "isolation.still_connected": "connectivity remains after the cut",
    "isolation.family_missing": "evidence for one address family is missing",
    "isolation.link_not_down": "the hypervisor does not report the internet link down",
    "isolation.route_present": "a host-side forwarding path remains",
    "isolation.channel_not_separate": "management and internet share an interface",
    "isolation.management_unhealthy": "the management channel is unhealthy after the cut",
    "isolation.contradictory": "host-side and probe evidence disagree",
    # Distribution
    "distribution.missing_evidence": "approval or manifest is missing or malformed",
    "distribution.release_mismatch": "release reference or source commit differs",
    "distribution.unsupported_arch": "architecture is not Linux x86-64",
    "distribution.arch_mismatch": "architecture differs from the approval",
    "distribution.archive_mismatch": "archive name or digest differs from the approval",
    "distribution.unknown_channel": "the download channel is not in the approval",
    "distribution.mirror_counted_twice": "a mirror of one publisher was counted as an independent origin",
    "distribution.bad_path": "a member path is not a normalized relative path",
    "distribution.duplicate_member": "a member path repeats",
    "distribution.missing_member": "an approved member is missing",
    "distribution.extra_member": "an unapproved member is present",
    "distribution.irregular_member": "a member is not a regular file",
    "distribution.linked_member": "a member is a symlink or hard link",
    "distribution.mode_mismatch": "member permissions differ",
    "distribution.unsafe_mode": "member permissions are unsafe or a required binary is not executable",
    "distribution.size_mismatch": "member size differs",
    "distribution.hash_mismatch": "member SHA-256 differs",
    "distribution.role_missing": "runsc, sentry or prewarmer is not bound to its expected path",
    "distribution.invoked_after_mismatch": "an executable ran although the distribution did not match",
    # Preflight beyond the distribution
    "preflight.missing_evidence": "preflight evidence is missing or malformed",
    "preflight.version_mismatch": "the registered version differs",
    "preflight.metadata_mismatch": "trace metadata does not match the small raw profile",
    # Monitored startup
    "startup.missing_evidence": "startup evidence is missing or malformed",
    "startup.env_override": "the runtime environment is not the cleared allowlist",
    "startup.flag_missing": "a required runtime flag is missing or a forbidden one is present",
    "startup.session_config_mismatch": "the session configuration differs from the reviewed one",
    "startup.create_failed": "sandbox creation failed",
    "startup.state_mismatch": "the sandbox is not in the created state with the controller's ID",
    "startup.version_mismatch": "the runtime reports a different version",
    "startup.listener_mismatch": "the listener endpoint or owner differs",
    "startup.no_connection": "no sink connection reached the listener",
    "startup.extra_connection": "more than one connection reached the listener",
    "startup.handshake": "the sink handshake is missing or has another version",
    "startup.peer_unbound": "the connecting peer is not the approved sentry",
    "startup.session_missing": "no trace session exists",
    "startup.session_ambiguous": "the session is not exactly the configured one",
    "startup.sink_mismatch": "the sink is not exactly the configured remote sink",
    "startup.counters_nonzero": "initial counters are not zero",
    "startup.workload_already_started": "the workload started before startup checks",
    # Negative controls
    "control.unknown_control": "unknown negative control",
    "control.missing_result": "the control has no creation result",
    "control.wrong_cause": "the control failed for an unintended reason",
    "control.warning_only": "the fault produced only a warning and the sandbox ran",
    "control.workload_started": "the workload started during a negative control",
    "control.no_workload_unproven": "nothing proves that the workload did not start",
    # Cut and series
    "cut.missing_evidence": "cut evidence is missing or malformed",
    "cut.order": "cut actions are missing, extra or out of order",
    "cut.action_failed": "a cut action failed",
    "cut.session_changed": "the session differs from the startup session",
    "cut.drain_failed": "a drain failed",
    "cut.connection_closed": "the sink connection closed",
    "cut.no_connection": "no sink connection at the cut",
    "cut.extra_connection": "more than one sink connection",
    "cut.connection_changed": "the sink connection or source epoch changed",
    "cut.lossy": "a drop counter is positive",
    "cut.counter_decrease": "a cumulative counter decreased",
    "cut.malformed_frames": "invalid or truncated frames were seen",
    "cut.empty": "the cut holds no new frames",
    "cut.async_between_drains": "frames arrived after the pause",
    "series.order": "a later cut begins before or at the previous resume",
    "series.count": "the series has the wrong number of cuts",
    "series.not_clean": "at least one cut in the series is not clean",
    "series.identity_changed": "session or connection changed inside the series",
    # Case and pair evidence
    "pair.missing_evidence": "case evidence is missing or malformed",
    "pair.case_unknown": "the case is not one of the two fixed cases",
    "pair.missing_source_identity": "the controller-supplied runtime identity is missing",
    "pair.raw_window_mismatch": "raw frames do not match the private window reference",
    "pair.invalid_frame": "a frame is malformed or unsupported",
    "pair.wrong_container": "a frame belongs to another container",
    "pair.wrong_thread": "frames come from more than one thread",
    "pair.wrong_workload": "the started workload is not the fixed canary in the planned mode",
    "pair.unpaired_enter": "an enter frame has no matching exit",
    "pair.missing_marker": "a read-open and close marker is missing",
    "pair.inconsistent_return": "the denied open has an unexpected return value",
    "pair.unexpected_pattern": "the frames do not show this case's fixed pattern",
    "pair.mount_unverified": "the read-only mount was not verified by the controller",
    "pair.mount_not_readonly": "the canary mount is not read-only",
    "pair.hash_missing": "a before or after hash is missing",
    "pair.different_target": "the paired read-only target hashes differ",
    "pair.hash_changed": "the canary changed during the case",
    "pair.startup_blocked": "monitored startup was not ready",
    "pair.cut_not_clean": "the cut around the case is not clean",
    "pair.cut_window_mismatch": "cut frame count differs from the window",
    "pair.duplicate_id": "the two cases share an identifier, epoch or window",
    "pair.not_matched": "the two cases do not form a matched idle and EROFS pair",
}


def known(code):
    return code in REASONS


class Findings:
    """Ordered, de-duplicated reason codes. Unknown codes are a programming error."""

    def __init__(self):
        self.codes = []

    def add(self, code):
        if code not in REASONS:
            raise KeyError(code)
        if code not in self.codes:
            self.codes.append(code)

    def extend(self, codes):
        for code in codes:
            self.add(code)

    def __bool__(self):
        return bool(self.codes)

    def __contains__(self, code):
        return code in self.codes
