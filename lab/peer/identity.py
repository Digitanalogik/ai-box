"""Pre-registered peer identity and kernel credential verification.

The supervisor registers run ID, attempt, source, epoch and the expected
producer PID/UID/GID *before* any event is received. The receiver then matches
the kernel-provided credentials of the connected peer against that
registration, independently of every field the peer sends.

A socket pair made by the parent is not identity proof: both ends were already
connected by the creator, so ``SO_PEERCRED`` reports the creator rather than
the child that later writes on it. Only a peer that connects to a listening
socket exposes its own credentials, which is why this experiment uses
listen/connect and demonstrates the expected identity at the receiver.

Synthetic data only. No privileges, no real credentials.
"""
import dataclasses
import os
import re
import socket
import struct
from dataclasses import dataclass

from controller.policy import POLICY_HASH
from observe.events import SCHEMA, Binding

# Linux struct ucred { pid_t pid; uid_t uid; gid_t gid; } is three 32-bit
# values, so the credential block is 12 bytes and not a packed short form.
UCRED = struct.Struct("3i")
UCRED_BYTES = UCRED.size

# The record contract stays the core's. These mirrors keep the lab from
# inventing a second, looser vocabulary.
SOURCES = frozenset(SCHEMA["properties"]["source"]["enum"])
RUNTIMES = frozenset(SCHEMA["properties"]["runtime"]["enum"])
BINDING_FIELDS = tuple(field.name for field in dataclasses.fields(Binding))

_ID32 = re.compile(r"^[a-f0-9]{32}$")
_ID64 = re.compile(r"^[a-f0-9]{64}$")
_POD = re.compile(r"^[a-f0-9-]{36}$")


class IdentityError(Exception):
    """A registration or a credential block was refused."""


@dataclass(frozen=True)
class PeerCredentials:
    """Kernel-provided credentials of one connected peer."""
    pid: int
    uid: int
    gid: int

    def as_dict(self):
        return {"pid": self.pid, "uid": self.uid, "gid": self.gid}

    def label(self):
        return f"{self.pid}/{self.uid}/{self.gid}"


@dataclass(frozen=True)
class ProducerIdentity:
    """One pre-registered synthetic producer.

    Every field is assigned by the supervisor before the producer connects.
    The credentials come from the retained process handle and the current
    user, never from a message field.
    """
    run_id: str
    attempt: int
    source: str
    source_epoch: str
    credentials: PeerCredentials

    def __post_init__(self):
        if type(self.run_id) is not str or not _ID32.fullmatch(self.run_id):
            raise IdentityError("invalid run_id")
        if type(self.source_epoch) is not str or not _ID32.fullmatch(self.source_epoch):
            raise IdentityError("invalid source_epoch")
        if type(self.attempt) is not int or self.attempt < 1:
            raise IdentityError("invalid attempt")
        if self.source not in SOURCES:
            raise IdentityError("invalid source")
        if (type(self.credentials) is not PeerCredentials
                or self.credentials.pid < 0 or self.credentials.uid < 0
                or self.credentials.gid < 0):
            raise IdentityError("invalid credentials")

    def as_dict(self):
        return {"run_id": self.run_id, "attempt": self.attempt,
                "source": self.source, "source_epoch": self.source_epoch,
                **self.credentials.as_dict()}


def peer_credentials(conn):
    """Read the kernel credentials of a connected peer.

    Raises IdentityError when SO_PEERCRED is unavailable or short, so a
    missing credential check can never be mistaken for a passed one.
    """
    if not hasattr(socket, "SO_PEERCRED"):
        raise IdentityError("SO_PEERCRED unavailable")
    try:
        raw = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_BYTES)
    except OSError as exc:
        raise IdentityError(f"SO_PEERCRED failed: {type(exc).__name__}") from exc
    if len(raw) != UCRED_BYTES:
        raise IdentityError(f"short credential block: {len(raw)}")
    pid, uid, gid = UCRED.unpack(raw)
    return PeerCredentials(pid, uid, gid)


def process_state(pid):
    """Linux process state of a PID, or None when it is not observable."""
    if type(pid) is not int or pid <= 0:
        return None
    try:
        with open(f"/proc/{pid}/stat", "rb") as stream:
            tail = stream.read(4096).rsplit(b")", 1)[-1].split()
    except OSError:
        return None
    return tail[0].decode("ascii") if tail and tail[0] else None


def is_live(pid):
    """True when the PID exists and is not a reaped zombie."""
    state = process_state(pid)
    return state is not None and state != "Z"


def validate_binding(data):
    """Rebuild a Binding from a registration and refuse anything else.

    A stale policy digest is refused instead of being normalized, so a peer
    can not bind a run to a policy this checkout does not carry.
    """
    if type(data) is not dict or set(data) != set(BINDING_FIELDS):
        raise IdentityError("binding fields")
    if data["policy_digest"] != POLICY_HASH:
        raise IdentityError("stale policy digest")
    if type(data["run_id"]) is not str or not _ID32.fullmatch(data["run_id"]):
        raise IdentityError("binding run_id")
    if type(data["attempt"]) is not int or data["attempt"] < 1:
        raise IdentityError("binding attempt")
    for name in ("task_digest", "source_digest", "workload_digest", "container_id"):
        if type(data[name]) is not str or not _ID64.fullmatch(data[name]):
            raise IdentityError(f"binding {name}")
    if data["runtime"] not in RUNTIMES:
        raise IdentityError("binding runtime")
    if data["pod_uid"] is not None and (
            type(data["pod_uid"]) is not str or not _POD.fullmatch(data["pod_uid"])):
        raise IdentityError("binding pod_uid")
    try:
        return Binding(**data)
    except TypeError as exc:
        raise IdentityError("binding") from exc


def current_credentials():
    """Credentials of this process, used to register an expected producer."""
    return PeerCredentials(os.getpid(), os.getuid(), os.getgid())
