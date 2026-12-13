"""Private pathname Unix sockets with kernel credentials and bounded frames.

SOCK_SEQPACKET is preferred because the kernel preserves message boundaries,
so a partial frame is visible instead of being silently joined. When the
kernel refuses it, the experiment records an explicit, reported downgrade to
SOCK_STREAM with SO_PEERCRED and a bounded length prefix. It never downgrades
silently and never treats an unavailable credential check as a passed one.

Every receive is bounded, every ancillary descriptor or credential message is
refused before normalization, and every timeout becomes an explicit reason.
"""
import os
import shutil
import socket
import struct
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic_ns

from lab.peer import protocol
from lab.peer.identity import UCRED_BYTES, peer_credentials
from lab.peer.protocol import ProtocolError

# The bound lives in protocol.py so one value serves both checks: a READY frame
# must be able to carry verbatim the very pathname this module refuses to bind.
# Linux sun_path holds 108 bytes including the NUL; stay clear of the limit so
# a deeper checkout fails with an actionable reason instead of ENAMETOOLONG.
MAX_SOCKET_PATH_BYTES = protocol.MAX_SOCKET_PATH_BYTES
DEFAULT_TIMEOUT_S = 30.0
MAX_CHILD_WAIT_S = 5.0


class BlockedCapability(Exception):
    """An OS feature the experiment needs is missing. Never worked around."""

    def __init__(self, feature, reason, action):
        super().__init__(f"{feature}: {reason}")
        self.feature = feature
        self.reason = reason
        self.action = action

    def as_dict(self):
        return {"feature": self.feature, "reason": self.reason,
                "action": self.action}


@dataclass
class Capabilities:
    """What this host actually provides, probed and not assumed."""
    linux: bool
    seqpacket: bool
    stream: bool
    peercred: bool
    ancillary: bool
    notes: tuple = field(default_factory=tuple)

    def as_dict(self):
        return {"linux": self.linux, "seqpacket": self.seqpacket,
                "stream": self.stream, "peercred": self.peercred,
                "ancillary": self.ancillary, "notes": list(self.notes)}


@dataclass(frozen=True)
class Transport:
    """The selected transport and why it was selected."""
    kind: str
    socket_type: int
    peercred: bool
    length_prefix: bool
    downgraded: bool
    reason: str

    def as_dict(self):
        return {"kind": self.kind, "peercred": self.peercred,
                "length_prefix": self.length_prefix,
                "downgraded": self.downgraded, "reason": self.reason}


def _try_socket_type(socket_type, directory):
    """Bind and listen once, so the probe measures the real kernel answer."""
    path = directory / f"probe-{socket_type}.sock"
    try:
        sock = socket.socket(socket.AF_UNIX, socket_type)
    except OSError as exc:
        return False, f"socket creation refused: {type(exc).__name__}"
    try:
        sock.bind(str(path))
        sock.listen(1)
    except OSError as exc:
        return False, f"bind refused: {type(exc).__name__} {exc.errno}"
    finally:
        sock.close()
        path.unlink(missing_ok=True)
    return True, ""


def _try_peercred():
    """SO_PEERCRED must return a full 12-byte credential block."""
    if not hasattr(socket, "SO_PEERCRED"):
        return False, "SO_PEERCRED constant missing"
    try:
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    except OSError:
        try:
            a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        except OSError as exc:
            return False, f"socketpair refused: {type(exc).__name__}"
    try:
        raw = a.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_BYTES)
    except OSError as exc:
        return False, f"getsockopt refused: {type(exc).__name__}"
    finally:
        a.close()
        b.close()
    return len(raw) == 12, f"credential block {len(raw)} bytes"


def probe():
    """Measure the host once. The result is reported, never assumed."""
    notes = []
    linux = sys.platform.startswith("linux") and os.name == "posix"
    directory = Path(tempfile.mkdtemp(prefix="peer-probe-"))
    try:
        os.chmod(directory, 0o700)
        seqpacket, seq_reason = _try_socket_type(socket.SOCK_SEQPACKET, directory)
        stream, stream_reason = _try_socket_type(socket.SOCK_STREAM, directory)
        peercred, cred_reason = _try_peercred()
        ancillary = (hasattr(socket, "CMSG_SPACE") and hasattr(socket, "SCM_RIGHTS")
                     and hasattr(socket, "SCM_CREDENTIALS"))
    finally:
        shutil.rmtree(directory, ignore_errors=True)
    notes.append(f"seqpacket: {seq_reason or 'available'}")
    notes.append(f"stream: {stream_reason or 'available'}")
    notes.append(f"peercred: {cred_reason or 'available'}")
    notes.append(f"ancillary: {'available' if ancillary else 'unavailable'}")
    if not linux:
        notes.append("not a Linux host; the experiment is Linux-only")
    return Capabilities(linux=linux, seqpacket=seqpacket, stream=stream,
                        peercred=peercred, ancillary=ancillary, notes=tuple(notes))


def choose(caps):
    """Select a transport or refuse the experiment. No silent downgrade."""
    if not caps.linux:
        raise BlockedCapability("linux", "the experiment is Linux-only",
                                "run on a Linux host")
    if not caps.peercred:
        raise BlockedCapability("SO_PEERCRED", "kernel peer credentials unavailable",
                                "run on a host whose kernel exposes SO_PEERCRED")
    if caps.seqpacket:
        return Transport("seqpacket", socket.SOCK_SEQPACKET, True, False, False,
                         "SOCK_SEQPACKET preserves message boundaries")
    if caps.stream:
        return Transport("stream", socket.SOCK_STREAM, True, True, True,
                         "SOCK_SEQPACKET refused; documented SOCK_STREAM fallback "
                         "with SO_PEERCRED and a bounded length prefix")
    raise BlockedCapability("AF_UNIX", "no usable Unix socket type",
                            "run on a host that allows AF_UNIX sockets")


def check_path(path):
    """Refuse a pathname the kernel cannot bind instead of failing obscurely.

    The kernel measures the *resolved* name, so both the given form and the
    resolved form are bounded. A deep checkout then fails with an actionable
    reason instead of ENAMETOOLONG at bind time.
    """
    text = str(path)
    try:
        resolved = str(Path(text).resolve())
    except OSError:
        resolved = text
    longest = max(len(text.encode("utf-8")), len(resolved.encode("utf-8")))
    if longest > MAX_SOCKET_PATH_BYTES:
        raise BlockedCapability(
            "socket path", f"{longest} bytes exceeds {MAX_SOCKET_PATH_BYTES}",
            "run the experiment from a shorter working directory")
    return path


def private_directory(path):
    """Create or reuse a 0700 directory and verify the mode afterwards."""
    path = Path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    if path.stat().st_mode & 0o777 != 0o700:
        raise BlockedCapability("directory mode", f"{path.stat().st_mode & 0o777:o}",
                                "umask prevents a private 0700 directory")
    return path


def listen(path, transport):
    """Bind a private pathname socket and return the listening socket."""
    check_path(path)
    sock = socket.socket(socket.AF_UNIX, transport.socket_type)
    try:
        sock.bind(str(path))
        os.chmod(str(path), 0o600)
        sock.listen(1)
    except BaseException:
        sock.close()
        raise
    return sock


def connect(path, transport):
    check_path(path)
    sock = socket.socket(socket.AF_UNIX, transport.socket_type)
    try:
        sock.connect(str(path))
    except BaseException:
        sock.close()
        raise
    return sock


class Channel:
    """One bounded connection. Frames in, frames out, nothing unbounded.

    A peer that attaches an ancillary descriptor or a credential message is
    refused before normalization: this experiment transfers no file descriptors
    and treats an unexpected one as a protocol violation, not as data.
    """

    def __init__(self, conn, transport, *, timeout=DEFAULT_TIMEOUT_S):
        self._conn = conn
        self._transport = transport
        self._ancillary = (socket.CMSG_SPACE(1)
                           if hasattr(socket, "CMSG_SPACE") else 0)
        self._buffer = bytearray()
        self._framed = False
        self._need = 0
        conn.settimeout(timeout)

    @property
    def kind(self):
        return self._transport.kind

    @property
    def ancillary_supported(self):
        return bool(self._ancillary)

    def fileno(self):
        """The descriptor, so a blocking select() loop can watch this channel."""
        return self._conn.fileno()

    def peer_credentials(self):
        """Kernel credentials of the connected peer. Never a message field."""
        return peer_credentials(self._conn)

    def recv_until(self, deadline_ns):
        """One absolute budget across fragments, restoring the regular timeout."""
        previous = self._conn.gettimeout()
        self._read_deadline = deadline_ns
        try:
            self._remaining()
            result = self.recv()
            self._remaining()
            return result
        finally:
            self._read_deadline = None
            self._conn.settimeout(previous)

    def buffered_frame(self):
        return bool(self._transport.length_prefix and self._frame_ready())

    def _remaining(self):
        deadline = getattr(self, "_read_deadline", None)
        if deadline is not None:
            left = deadline - monotonic_ns()
            if left <= 0:
                raise ProtocolError("timeout", "frame deadline")
            current = self._conn.gettimeout()
            self._conn.settimeout(min(left / 1e9, current) if current else left / 1e9)

    def _read(self, size):
        """One bounded read that also reports any ancillary message."""
        self._remaining()
        if self._ancillary:
            data, ancillary, flags, _ = self._conn.recvmsg(size, self._ancillary)
        else:
            data, ancillary, flags = self._conn.recv(size), [], 0
        if ancillary:
            # recvmsg already installed any SCM_RIGHTS descriptors. Rejecting
            # the frame alone does not release those references.
            for level, kind, raw in ancillary:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    width = struct.calcsize("i")
                    for (fd,) in struct.iter_unpack("i", raw[:len(raw) // width * width]):
                        try:
                            os.close(fd)
                        except OSError:
                            pass  # do not retry close on a potentially recycled descriptor
            raise ProtocolError("unexpected_descriptor",
                                f"{len(ancillary)} ancillary messages")
        return data, flags

    def send(self, msg):
        """Send one validated, bounded frame."""
        self.send_raw(protocol.encode(msg))

    def send_raw(self, raw):
        """Send explicit bytes. The oversized negative case stays bounded."""
        if type(raw) is not bytes or not 0 < len(raw) <= protocol.MAX_PROBE_BYTES:
            raise ProtocolError("oversized", f"raw length {len(raw) if raw else 0}")
        if self._transport.length_prefix:
            self._conn.sendall(protocol.length_prefix(len(raw)) + raw)
        elif self._conn.send(raw) != len(raw):
            raise ProtocolError("truncated", "incomplete packet send")

    def send_probe(self, body, declared=None):
        """One deliberate bound violation, still bounded by MAX_PROBE_BYTES.

        Used only by the oversized negative case: the declared length may
        exceed the frame bound so the receiver must refuse it, while the bytes
        actually written stay inside the probe bound.
        """
        if type(body) is not bytes or len(body) > protocol.MAX_PROBE_BYTES:
            raise ProtocolError("oversized", "probe body too large")
        length = len(body) if declared is None else declared
        if type(length) is not int or not 0 <= length <= protocol.MAX_PROBE_BYTES:
            raise ProtocolError("oversized", f"declared {length!r}")
        if self._transport.length_prefix:
            self._conn.sendall(protocol.LENGTH_PREFIX.pack(length) + body)
        else:
            self._conn.send(body)

    def send_with_descriptor(self, body, fd):
        """Attach exactly one descriptor. Only the smuggling negative case uses it."""
        if not (hasattr(socket, "SCM_RIGHTS") and hasattr(socket, "SCM_CREDENTIALS")):
            raise ProtocolError("unexpected_descriptor", "SCM_RIGHTS unavailable")
        if type(body) is not bytes or not 0 < len(body) <= protocol.MAX_FRAME_BYTES:
            raise ProtocolError("oversized", "descriptor probe body")
        self._conn.sendmsg([body], [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                                     struct.pack("i", fd))])

    def recv(self):
        """Return exactly one decoded frame or raise ProtocolError."""
        try:
            if self._transport.length_prefix:
                return self._recv_stream()
            data, flags = self._read(protocol.MAX_FRAME_BYTES)
            if flags & socket.MSG_TRUNC:
                raise ProtocolError("oversized", "datagram exceeded the bound")
            if flags & socket.MSG_CTRUNC:
                raise ProtocolError("unexpected_descriptor", "truncated credentials")
            if not data:
                raise ProtocolError("unexpected_eof", "peer closed the connection")
            return protocol.validate(protocol.decode(data))
        except TimeoutError as exc:
            raise ProtocolError("timeout", "no frame within the bound") from exc

    def _recv_stream(self):
        """Length-prefixed fallback. A split frame is completed, never joined."""
        while True:
            if self._frame_ready():
                return self._take_framed()
            data, flags = self._read(protocol.MAX_FRAME_BYTES)
            if flags & socket.MSG_CTRUNC:
                raise ProtocolError("unexpected_descriptor", "truncated credentials")
            if not data:
                if self._buffer:
                    raise ProtocolError("truncated", "peer closed mid-frame")
                raise ProtocolError("unexpected_eof", "peer closed the connection")
            self._buffer.extend(data)
            if self._frame_ready():
                return self._take_framed()
            if len(self._buffer) > protocol.MAX_FRAME_BYTES + protocol.LENGTH_PREFIX_BYTES:
                raise ProtocolError("oversized", "stream exceeded the bound")

    def _frame_ready(self):
        """True when the buffer already holds one complete declared frame.

        A coalesced write can deliver the next frame before the descriptor is
        read again, so the buffer is checked before blocking on a socket that
        has nothing left to give. Blocking there would strand a delivered
        frame until an unrelated one arrived.
        """
        if not self._framed:
            if len(self._buffer) < protocol.LENGTH_PREFIX_BYTES:
                return False
            self._need = protocol.LENGTH_PREFIX_BYTES + protocol.parse_length_prefix(
                bytes(self._buffer[:protocol.LENGTH_PREFIX_BYTES]))
            self._framed = True
        return len(self._buffer) >= self._need

    def _take_framed(self):
        """Cut exactly the declared frame out of the buffer. Never a guess."""
        cut = protocol.LENGTH_PREFIX_BYTES
        body = bytes(self._buffer[cut:self._need])
        del self._buffer[:self._need]
        self._framed, self._need = False, 0
        return protocol.validate(protocol.decode(body))

    def close(self):
        try:
            self._conn.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def accept(listening, transport, *, timeout=DEFAULT_TIMEOUT_S):
    """Accept one connection and wrap it. Only one peer is ever accepted."""
    listening.settimeout(timeout)
    try:
        conn, _ = listening.accept()
    except TimeoutError as exc:
        raise ProtocolError("timeout", "no peer connected") from exc
    return Channel(conn, transport)


def now_ns():
    """Monotonic receipt timestamp. Comparable across processes on one host."""
    return monotonic_ns()
