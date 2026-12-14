"""Bounded wire format for the W02 Q3 local peer experiment.

Observation, durable acknowledgement and stop request are three distinct
messages with three distinct purposes. They are never inferred from a payload
and never share a kind, so a stored fact can not be confused with a receipt
and a receipt can not be confused with a stop.

Every frame is bounded, carries the protocol version and is rejected before
any normalization when it has duplicate keys, a non-finite constant, an
unknown version, a missing or wrongly typed field, an unexpected length or an
ancillary descriptor. The record contract itself stays
``contracts/audit_event.schema.json``; this module only frames it.

Lab only. Synthetic data, no shared file is modified.
"""
import json
import re
import struct

from controller.policy import reject

PROTOCOL_VERSION = 1

# Every read, frame and queue in the experiment stays inside these bounds.
MAX_FRAME_BYTES = 64 * 1024
MAX_CONTROL_FIELDS = 32
MAX_INJECTIONS = 8
MAX_ENVELOPE_FIELDS = 16
MAX_PROBE_BYTES = 4 * MAX_FRAME_BYTES
MAX_REASON_BYTES = 96
MAX_RULE_BYTES = 16
# Linux sun_path holds 108 bytes including the NUL. The bound stays clear of
# the limit so a pathname the kernel cannot bind is refused with an actionable
# reason instead of ENAMETOOLONG, and a READY frame can carry such a pathname
# verbatim. transport.py uses this one value for both checks.
MAX_SOCKET_PATH_BYTES = 100

# Message kinds. The three roles stay separate on the wire.
OBSERVATION = "observation"       # synthetic producer -> receiver
DURABLE_ACK = "durable_ack"       # receiver -> producer, only after a confirmed write
STOP_REQUEST = "stop"             # supervisor -> child

HELLO = "hello"                   # child -> supervisor
REGISTER = "register"             # supervisor -> receiver
START = "start"                   # supervisor -> producer
READY = "ready"                   # receiver -> supervisor
REGISTERED = "registered"         # receiver -> supervisor
PEER_VERIFIED = "peer_verified"   # receiver -> supervisor
NOTE = "note"                     # child -> supervisor
STORED = "stored"                 # receiver -> supervisor, durable acknowledgement
NOT_STORED = "not_stored"         # receiver -> supervisor, explicitly not stored
DECISION = "decision"             # receiver -> supervisor, local decision
RESULT = "result"                 # receiver -> supervisor, binding seal
STOPPED = "stopped"               # child -> supervisor
EXIT = "exit"                     # child -> supervisor
ERROR = "error"                   # child -> supervisor

# Lab-local control messages of the stop probe only (Q3b task 1.7). They carry
# the grant lifecycle between the independent supervisor and the fixed worker:
# a bounded work request, the test-only grant that authorises one fixed item,
# its explicit denial, and the worker's own quiescence acknowledgement. None
# of them reaches the receiver's peer protocol, and none may open an admission.
WORK_REQUEST = "work_request"     # worker -> supervisor, next fixed item
GRANT = "grant"                   # supervisor -> worker, one authorised item
DENIAL = "denial"                 # supervisor -> worker, explicit refusal
QUIESCENT = "quiescent"           # worker -> supervisor, work ceased

# Lab-local control messages of the exit probe only (Q3c). They carry the
# pre-append barrier lifecycle between the independent supervisor and the
# barrier receiver: the receiver's bounded notification that it holds one
# pending write, the supervisor's explicit permission to proceed with exactly
# that write, and the receiver's return observation of the real append.
# Cancellation reuses STOP_REQUEST; none of them reaches the worker, and none
# may open an admission.
BARRIER = "barrier"               # receiver -> supervisor, pre-append barrier held
BARRIER_GO = "barrier_go"         # supervisor -> receiver, proceed with the one write
APPEND_RETURN = "append_return"   # receiver -> supervisor, the real append returned

CONTROL_KINDS = frozenset({HELLO, REGISTER, START, READY, REGISTERED,
                           PEER_VERIFIED, NOTE, STORED, NOT_STORED, DECISION,
                           RESULT, STOPPED, EXIT, ERROR, WORK_REQUEST, GRANT,
                           DENIAL, QUIESCENT, BARRIER, BARRIER_GO, APPEND_RETURN})
KINDS = CONTROL_KINDS | {OBSERVATION, DURABLE_ACK, STOP_REQUEST}

# Reasons are a fixed allowlist so a child can not put free text in a report.
NOTE_REASONS = frozenset({
    "observation_sent", "stall_entered", "peer_identity_mismatch", "peer_binding",
    "protocol_error", "timeout", "receiver_deadline", "save_failure",
    "queue_full", "not_stored", "session_gap", "closed_by_supervisor",
    "owner_death", "restart", "reconciled", "withheld", "stopped",
    "unexpected_descriptor", "oversized", "truncated", "unexpected_eof",
    "duplicate_key", "unknown_version", "invalid_frame", "child_error",
    "receiver_silent", "receiver_exited", "blocked_capability", "path_too_long",
    "registration_rejected", "no_final_frame", "impostor",
})
ERROR_REASONS = frozenset({"protocol_error", "child_error", "registration_rejected",
                           "receiver_deadline", "timeout", "blocked_capability"})
# A denial states one bounded reason. "withheld" is the probe's grant closure;
# the others mirror the registration refusals a worker can be shown.
DENIAL_REASONS = frozenset({"withheld", "closed_by_supervisor",
                            "registration_rejected", "epoch_mismatch"})

_TRANSPORTS = frozenset({"seqpacket", "stream"})
_ROLES = frozenset({"receiver", "producer"})
_ID32 = re.compile(r"^[a-f0-9]{32}$")
_ID64 = re.compile(r"^[a-f0-9]{64}$")

# Length prefix of the documented SOCK_STREAM fallback.
LENGTH_PREFIX = struct.Struct("!I")
LENGTH_PREFIX_BYTES = LENGTH_PREFIX.size


class ProtocolError(ValueError):
    """A frame was rejected before normalization. The reason is a fixed code."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


def encode(obj):
    """Serialize one bounded frame. Oversized or non-finite content is refused."""
    if type(obj) is not dict:
        raise ProtocolError("invalid_frame", "expected an object")
    try:
        raw = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                         allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as exc:
        raise ProtocolError("invalid_frame", type(exc).__name__) from exc
    if len(raw) > MAX_FRAME_BYTES:
        raise ProtocolError("oversized", f"{len(raw)} bytes")
    return raw


def _unique_object(pairs):
    """Mirror the reviewed strict parser: a repeated key is never accepted."""
    out = {}
    for key, value in pairs:
        if key in out:
            raise ProtocolError("duplicate_key", key)
        out[key] = value
    return out


def decode(raw):
    """Decode one bounded frame and require the common version and kind."""
    if type(raw) is not bytes:
        raise ProtocolError("invalid_frame", "expected bytes")
    if not raw:
        raise ProtocolError("unexpected_eof", "empty frame")
    if len(raw) > MAX_FRAME_BYTES:
        raise ProtocolError("oversized", f"{len(raw)} bytes")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=reject)
    except ProtocolError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("invalid_frame", type(exc).__name__) from exc
    if type(obj) is not dict:
        raise ProtocolError("invalid_frame", "expected an object")
    if len(obj) > MAX_CONTROL_FIELDS:
        raise ProtocolError("invalid_frame", "too many fields")
    version = obj.get("version")
    if type(version) is not int or version != PROTOCOL_VERSION:
        raise ProtocolError("unknown_version", repr(version))
    kind = obj.get("kind")
    if type(kind) is not str or kind not in KINDS:
        raise ProtocolError("invalid_frame", "unknown kind")
    missing = REQUIRED[kind] - obj.keys()
    if missing:
        raise ProtocolError("invalid_frame", "missing " + ",".join(sorted(missing)))
    return obj


def _integer(obj, name, minimum=0, maximum=2**63 - 1):
    value = obj.get(name)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ProtocolError("invalid_frame", f"bad {name}")
    return value


def _hex(obj, name, pattern, length):
    value = obj.get(name)
    if type(value) is not str or len(value) != length or not pattern.fullmatch(value):
        raise ProtocolError("invalid_frame", f"bad {name}")
    return value


def _string(obj, name, allowed=None, maximum=MAX_REASON_BYTES):
    value = obj.get(name)
    if type(value) is not str or not value or len(value) > maximum:
        raise ProtocolError("invalid_frame", f"bad {name}")
    if allowed is not None and value not in allowed:
        raise ProtocolError("invalid_frame", f"unlisted {name}")
    return value


def _boolean(obj, name):
    if type(obj.get(name)) is not bool:
        raise ProtocolError("invalid_frame", f"bad {name}")
    return obj[name]


def _reason(obj, name="reason", allowed=NOTE_REASONS):
    return _string(obj, name, allowed)


def _rules(obj):
    """A bounded list of policy rule codes. Each code is a short string."""
    if type(obj["rules"]) is not list or len(obj["rules"]) > MAX_CONTROL_FIELDS:
        raise ProtocolError("invalid_frame", "bad rules")
    for rule in obj["rules"]:
        if type(rule) is not str or not 0 < len(rule) <= MAX_RULE_BYTES:
            raise ProtocolError("invalid_frame", "bad rule")
    return obj["rules"]


# Required fields per kind, checked before any normalization.
REQUIRED = {
    OBSERVATION: frozenset({"envelope", "record"}),
    DURABLE_ACK: frozenset({"event_id", "sequence", "row_digest", "committed"}),
    STOP_REQUEST: frozenset({"reason"}),
    HELLO: frozenset({"role", "transport", "pid"}),
    REGISTER: frozenset({"run_id", "attempt", "source", "source_epoch",
                         "binding", "expected", "injections"}),
    START: frozenset({"scenario", "run_id", "attempt", "source", "source_epoch",
                      "binding"}),
    READY: frozenset({"transport", "socket", "receiver_ns"}),
    REGISTERED: frozenset({"run_id", "attempt", "source", "source_epoch",
                           "epoch_matches"}),
    PEER_VERIFIED: frozenset({"pid", "uid", "gid", "expected_pid", "matches"}),
    NOTE: frozenset({"reason", "receiver_ns"}),
    STORED: frozenset({"event_id", "sequence", "row_digest", "committed",
                       "receiver_ns"}),
    NOT_STORED: frozenset({"event_id", "sequence", "reason", "receiver_ns"}),
    DECISION: frozenset({"event_id", "sequence", "action", "stored", "accepted",
                         "committed", "rules", "receiver_ns"}),
    RESULT: frozenset({"action", "rules", "drain_host", "accepted", "committed",
                       "acks", "receiver_ns"}),
    STOPPED: frozenset({"reason"}),
    EXIT: frozenset({"events", "acks", "verified", "reason", "receiver_ns"}),
    ERROR: frozenset({"reason", "message"}),
    WORK_REQUEST: frozenset({"sequence"}),
    GRANT: frozenset({"sequence", "grant_id"}),
    DENIAL: frozenset({"sequence", "reason"}),
    QUIESCENT: frozenset({"completed", "last_sequence", "receiver_ns"}),
    BARRIER: frozenset({"barrier_ns"}),
    BARRIER_GO: frozenset({"sequence"}),
    APPEND_RETURN: frozenset({"sequence", "append_ns", "resolve_ns"}),
}


def validate(msg):
    """Kind specific field checks. Returns the message or raises ProtocolError."""
    kind = msg["kind"]
    if kind in (WORK_REQUEST, GRANT, DENIAL, QUIESCENT):
        if (set(msg) != REQUIRED[kind] | {"kind", "version"}
                or type(msg["version"]) is not int or msg["version"] != PROTOCOL_VERSION):
            raise ProtocolError("invalid_frame", "unexpected probe fields or version")
    if kind == OBSERVATION:
        envelope, record = msg["envelope"], msg["record"]
        if type(envelope) is not dict or type(record) is not dict:
            raise ProtocolError("invalid_frame", "expected objects")
        if len(envelope) > MAX_ENVELOPE_FIELDS:
            raise ProtocolError("invalid_frame", "envelope too large")
        for name in ("declared_pid", "declared_uid", "declared_gid", "sent_ns"):
            _integer(envelope, name)
        _integer(envelope, "sequence", minimum=1)
        # The identity fields are checked here so a malformed frame never
        # reaches normalization. The full audit schema stays the core's.
        for name in ("event_id", "run_id", "source_epoch"):
            _hex(record, name, _ID32, 32)
        for name in ("source", "event", "trust", "schema", "occurred_at",
                     "received_at"):
            _string(record, name)
        _integer(record, "attempt", minimum=1)
        _integer(record, "sequence", minimum=1)
    elif kind == DURABLE_ACK:
        _hex(msg, "event_id", _ID32, 32)
        _integer(msg, "sequence", minimum=1)
        _hex(msg, "row_digest", _ID64, 64)
        _integer(msg, "committed", minimum=0)
    elif kind in (STOP_REQUEST, STOPPED):
        _reason(msg)
        if kind == STOPPED:
            # A STOPPED frame may summarise what the child did. STOP_REQUEST
            # never carries a summary, so those fields stay absent there.
            for name in ("events", "acks", "receiver_ns"):
                if name in msg:
                    _integer(msg, name, minimum=0)
    elif kind == HELLO:
        _string(msg, "role", _ROLES)
        _string(msg, "transport", _TRANSPORTS)
        _integer(msg, "pid")
    elif kind == REGISTER:
        _hex(msg, "run_id", _ID32, 32)
        _integer(msg, "attempt", minimum=1)
        _string(msg, "source")
        _hex(msg, "source_epoch", _ID32, 32)
        if type(msg["binding"]) is not dict or type(msg["expected"]) is not dict:
            raise ProtocolError("invalid_frame", "expected objects")
        if len(msg["binding"]) > MAX_CONTROL_FIELDS:
            raise ProtocolError("invalid_frame", "binding too large")
        if type(msg["injections"]) is not dict:
            raise ProtocolError("invalid_frame", "expected injections object")
        if len(msg["injections"]) > MAX_INJECTIONS:
            raise ProtocolError("invalid_frame", "too many injections")
        for name in ("pid", "uid", "gid"):
            _integer(msg["expected"], name)
    elif kind == START:
        _string(msg, "scenario", maximum=64)
        _hex(msg, "run_id", _ID32, 32)
        _integer(msg, "attempt", minimum=1)
        _string(msg, "source")
        _hex(msg, "source_epoch", _ID32, 32)
        if type(msg["binding"]) is not dict or len(msg["binding"]) > MAX_CONTROL_FIELDS:
            raise ProtocolError("invalid_frame", "bad binding")
        if "declared_pid" in msg:
            _integer(msg, "declared_pid")
    elif kind == READY:
        _string(msg, "transport", _TRANSPORTS)
        _string(msg, "socket", maximum=MAX_SOCKET_PATH_BYTES)
        _integer(msg, "receiver_ns")
    elif kind == REGISTERED:
        _hex(msg, "run_id", _ID32, 32)
        _integer(msg, "attempt", minimum=1)
        _string(msg, "source")
        _hex(msg, "source_epoch", _ID32, 32)
        _boolean(msg, "epoch_matches")
    elif kind == PEER_VERIFIED:
        for name in ("pid", "uid", "gid", "expected_pid"):
            _integer(msg, name)
        _boolean(msg, "matches")
    elif kind == NOTE:
        _reason(msg)
        _integer(msg, "receiver_ns")
        # event_id is an identity, not a count: it is checked as hex below and
        # must never be run through the integer bound.
        for name in ("sequence", "sent_ns", "stall_ms", "frames"):
            if name in msg:
                _integer(msg, name, minimum=1 if name == "sequence" else 0)
        if "event_id" in msg:
            _hex(msg, "event_id", _ID32, 32)
    elif kind in (STORED, NOT_STORED, DECISION):
        _hex(msg, "event_id", _ID32, 32)
        _integer(msg, "sequence", minimum=1)
        _integer(msg, "receiver_ns")
        if kind == STORED:
            _hex(msg, "row_digest", _ID64, 64)
            _integer(msg, "committed", minimum=0)
        elif kind == NOT_STORED:
            _reason(msg)
        else:
            _string(msg, "action", maximum=32)
            _boolean(msg, "stored")
            _integer(msg, "accepted", minimum=0)
            _integer(msg, "committed", minimum=0)
            _rules(msg)
            # Whether this frame moved the watchdog beat. A storage retry of
            # an already-evaluated identity must not.
            if "beat" in msg:
                _boolean(msg, "beat")
    elif kind == RESULT:
        _string(msg, "action", maximum=32)
        _rules(msg)
        _boolean(msg, "drain_host")
        _integer(msg, "accepted", minimum=0)
        _integer(msg, "committed", minimum=0)
        _integer(msg, "acks", minimum=0)
        _integer(msg, "receiver_ns")
    elif kind == EXIT:
        _integer(msg, "events", minimum=0)
        _integer(msg, "acks", minimum=0)
        _boolean(msg, "verified")
        _reason(msg)
        _integer(msg, "receiver_ns")
        # The seal summary. An absent field means the receiver never reached
        # that stage, which the report records as a missing measurement.
        for name in ("stored", "accepted", "committed", "unique_rows",
                     "stall_entered_ns", "stall_end_ns", "stop_processed_ns"):
            if name in msg:
                _integer(msg, name, minimum=0)
        for name in ("sealed_complete", "gap_visible", "gate_drained"):
            if name in msg:
                _boolean(msg, name)
    elif kind == ERROR:
        _string(msg, "reason", ERROR_REASONS)
        _string(msg, "message", maximum=MAX_REASON_BYTES)
    elif kind == WORK_REQUEST:
        _integer(msg, "sequence", minimum=1)
    elif kind == GRANT:
        _integer(msg, "sequence", minimum=1)
        _hex(msg, "grant_id", _ID32, 32)
    elif kind == DENIAL:
        _integer(msg, "sequence", minimum=1)
        _string(msg, "reason", DENIAL_REASONS)
    elif kind == QUIESCENT:
        _integer(msg, "completed", minimum=0)
        _integer(msg, "last_sequence", minimum=0)
        _integer(msg, "receiver_ns")
    elif kind == BARRIER:
        _integer(msg, "barrier_ns")
    elif kind == BARRIER_GO:
        _integer(msg, "sequence", minimum=1)
    elif kind == APPEND_RETURN:
        _integer(msg, "sequence", minimum=1)
        _integer(msg, "append_ns")
        _integer(msg, "resolve_ns")
    else:  # pragma: no cover - decode() already refused the kind
        raise ProtocolError("invalid_frame", "unknown kind")
    return msg


def make(kind, **fields):
    """Build one framed message. The version is added here, never by a child."""
    if type(kind) is not str or kind not in KINDS:
        raise ProtocolError("invalid_frame", "unknown kind")
    msg = {"version": PROTOCOL_VERSION, "kind": kind, **fields}
    if len(msg) > MAX_CONTROL_FIELDS:
        raise ProtocolError("invalid_frame", "too many fields")
    validate(msg)
    return msg


def length_prefix(length):
    """Bounded length prefix used by the documented SOCK_STREAM fallback."""
    if type(length) is not int or not 0 <= length <= MAX_FRAME_BYTES:
        raise ProtocolError("oversized", f"length {length!r}")
    return LENGTH_PREFIX.pack(length)


def parse_length_prefix(raw):
    """Read one length prefix. An over-long length is refused before reading."""
    if len(raw) < LENGTH_PREFIX_BYTES:
        raise ProtocolError("truncated", "short length prefix")
    length = LENGTH_PREFIX.unpack_from(raw, 0)[0]
    if length > MAX_FRAME_BYTES:
        raise ProtocolError("oversized", f"length {length}")
    if length == 0:
        raise ProtocolError("invalid_frame", "zero length frame")
    return length
