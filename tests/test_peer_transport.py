"""Transport bounds over real private sockets, without spawning anything.

The identity claim of this lab rests on the kernel, so these tests read
SO_PEERCRED from sockets this process owns. A connecting socket exposes the
connecting process; a socket pair made by the parent reports the creator. That
difference is the whole reason the experiment uses listen/connect instead of
an inherited pair, and it is checked here rather than asserted in a comment.

Synthetic frames only. No privileges, no network, no subprocess.
"""
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

from lab.peer import identity, protocol, transport
from lab.peer.identity import IdentityError
from lab.peer.protocol import ProtocolError
from lab.peer.transport import BlockedCapability, Channel

TIMEOUT_S = 5.0


def digest64():
    """A 64-hex digest of synthetic randomness, for binding fixtures."""
    import hashlib
    return hashlib.sha256(os.urandom(16)).hexdigest()


class ShortCredentialBlock:
    """A peer endpoint whose credential read comes back short.

    ``socket.getsockopt`` is read-only, so the truncated block is produced by a
    proxy. The credential check must refuse it, never treat it as a pass.
    """

    def __init__(self, inner):
        self._inner = inner

    def getsockopt(self, *args):
        return b"\x00" * 8

    def close(self):
        self._inner.close()


def capabilities(**overrides):
    fields = {"linux": True, "seqpacket": True, "stream": True,
              "peercred": True, "ancillary": True}
    fields.update(overrides)
    return transport.Capabilities(**fields)


def hello(pid=1):
    return protocol.make(protocol.HELLO, role="producer", transport="seqpacket",
                         pid=pid)


class Selection(unittest.TestCase):
    def test_seqpacket_is_preferred_and_is_not_a_downgrade(self):
        chosen = transport.choose(capabilities())
        self.assertEqual(chosen.kind, "seqpacket")
        self.assertFalse(chosen.downgraded)
        self.assertFalse(chosen.length_prefix)
        self.assertTrue(chosen.peercred)
        self.assertIn("message boundaries", chosen.reason)

    def test_a_stream_fallback_is_recorded_as_an_explicit_downgrade(self):
        chosen = transport.choose(capabilities(seqpacket=False))
        self.assertEqual(chosen.kind, "stream")
        self.assertTrue(chosen.downgraded)
        self.assertTrue(chosen.length_prefix)
        self.assertIn("SOCK_SEQPACKET refused", chosen.reason)
        self.assertIn("length prefix", chosen.reason)

    def test_a_missing_credential_check_is_a_block_and_never_a_pass(self):
        blocked = (({"linux": False}, "linux"),
                   ({"peercred": False}, "SO_PEERCRED"),
                   ({"seqpacket": False, "stream": False}, "AF_UNIX"))
        for overrides, feature in blocked:
            with self.assertRaises(BlockedCapability, msg=overrides) as caught:
                transport.choose(capabilities(**overrides))
            self.assertEqual(caught.exception.feature, feature)
            self.assertTrue(caught.exception.reason)
            self.assertTrue(caught.exception.action)
            self.assertEqual(caught.exception.as_dict()["action"],
                             caught.exception.action)

    def test_probe_reports_what_the_host_actually_provides(self):
        measured = transport.probe()
        self.assertEqual(measured.linux,
                         sys.platform.startswith("linux") and os.name == "posix")
        self.assertEqual(len(measured.notes), 4 + (0 if measured.linux else 1))
        for note in measured.notes:
            self.assertIn(": ", note)
        self.assertEqual(measured.as_dict()["linux"], measured.linux)


class PrivateDirectory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="peer-trans-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_the_run_directory_is_private_and_stays_private_when_reused(self):
        path = transport.private_directory(self.root / "run")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        again = transport.private_directory(path)
        self.assertEqual(again.stat().st_mode & 0o777, 0o700)

    def test_a_pathname_the_kernel_cannot_bind_is_refused_with_an_action(self):
        deep = self.root / ("d" * 60) / ("e" * 40) / "peer.sock"
        with self.assertRaises(BlockedCapability) as caught:
            transport.check_path(deep)
        self.assertEqual(caught.exception.feature, "socket path")
        self.assertIn("bytes exceeds", caught.exception.reason)
        self.assertTrue(caught.exception.action)

    def test_a_pathname_at_the_bound_is_still_accepted(self):
        path = transport.check_path(
            Path("/" + "d" * (protocol.MAX_SOCKET_PATH_BYTES - 1)))
        self.assertEqual(len(str(path)), protocol.MAX_SOCKET_PATH_BYTES)


@unittest.skipUnless(hasattr(socket, "SO_PEERCRED"),
                     "SO_PEERCRED unavailable; the lab is Linux-only")
class Credentials(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="peer-cred-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.chosen = transport.choose(capabilities())

    def test_the_credential_block_is_three_32_bit_values(self):
        self.assertEqual(identity.UCRED_BYTES, 12)
        pid, uid, gid = identity.UCRED.unpack(
            identity.UCRED.pack(os.getpid(), os.getuid(), os.getgid()))
        self.assertEqual((pid, uid, gid), (os.getpid(), os.getuid(), os.getgid()))

    def test_a_socket_pair_reports_the_creator_not_the_writer(self):
        # The documented pitfall: both ends were connected by this process, so
        # the kernel names the creator. An inherited pair can not prove who
        # wrote on it, which is why the lab uses listen/connect.
        left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        for end in (left, right):
            credentials = identity.peer_credentials(end)
            self.assertEqual(credentials.pid, os.getpid())
            self.assertEqual(credentials.uid, os.getuid())
            self.assertEqual(credentials.label(),
                                 f"{os.getpid()}/{os.getuid()}/{os.getgid()}")

    def test_a_connecting_socket_exposes_the_connecting_process(self):
        path = self.root / "peer.sock"
        listening = transport.listen(path, self.chosen)
        self.addCleanup(listening.close)
        connector = transport.connect(path, self.chosen)
        self.addCleanup(connector.close)
        listening.settimeout(TIMEOUT_S)
        raw, _ = listening.accept()
        self.addCleanup(raw.close)
        accepted = Channel(raw, self.chosen, timeout=TIMEOUT_S)
        self.assertEqual(accepted.peer_credentials().pid, os.getpid())
        self.assertEqual(identity.peer_credentials(connector).pid, os.getpid())

    def test_a_short_credential_block_is_refused_not_assumed(self):
        left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        # socket.getsockopt is read-only, so the short block comes from a
        # proxy: the check must refuse it rather than treat it as a pass.
        with self.assertRaises(IdentityError) as caught:
            identity.peer_credentials(ShortCredentialBlock(left))
        self.assertIn("short credential block", str(caught.exception))

    def test_registration_fields_are_checked_before_any_event(self):
        credentials = identity.PeerCredentials(os.getpid(), os.getuid(), os.getgid())
        good = {"run_id": "a" * 32, "attempt": 1, "source": "sensor",
                "source_epoch": "b" * 32, "credentials": credentials}
        identity.ProducerIdentity(**good)
        for overrides in ({"run_id": "A" * 32}, {"attempt": 0},
                          {"source": "not-a-source"}, {"source_epoch": "c"},
                          {"credentials": (os.getpid(), 0, 0)}):
            with self.assertRaises(identity.IdentityError, msg=overrides):
                identity.ProducerIdentity(**{**good, **overrides})

    def test_a_binding_with_a_stale_policy_digest_is_refused(self):
        from controller.policy import POLICY_HASH
        from lab.peer.identity import BINDING_FIELDS
        from observe.events import uid
        binding = {"run_id": uid(), "attempt": 1, "task_digest": digest64(),
                   "source_digest": digest64(), "workload_digest": digest64(),
                   "runtime": "simulation", "container_id": digest64(),
                   "policy_digest": POLICY_HASH, "pod_uid": None}
        self.assertEqual(set(binding), set(BINDING_FIELDS))
        rebuilt = identity.validate_binding(binding)
        self.assertEqual(rebuilt.run_id, binding["run_id"])
        stale = dict(binding, policy_digest="f" * 64)
        with self.assertRaises(identity.IdentityError):
            identity.validate_binding(stale)
        with self.assertRaises(identity.IdentityError):
            identity.validate_binding(dict(binding, runtime="not-a-runtime"))
        with self.assertRaises(identity.IdentityError):
            identity.validate_binding(dict(binding, extra=1))

    def test_process_state_is_measured_or_reported_absent(self):
        # A running process is S or R; what matters is that an unobservable pid
        # is reported absent instead of being guessed.
        self.assertIn(identity.process_state(os.getpid()), ("S", "R"))
        self.assertTrue(identity.is_live(os.getpid()))
        self.assertIsNone(identity.process_state(0))
        self.assertFalse(identity.is_live(-1))
        self.assertIsNone(identity.process_state("not-a-pid"))


class ChannelPair:
    """Shared fixtures: one private socket, two bounded channels."""

    def select(self):
        return transport.choose(capabilities())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="peer-chan-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.chosen = self.select()
        self.path = self.root / "peer.sock"
        self.listening = transport.listen(self.path, self.chosen)
        self.addCleanup(self.listening.close)

    def pair(self, chosen=None, timeout=TIMEOUT_S):
        chosen = chosen or self.chosen
        connector = transport.connect(self.path, chosen)
        self.listening.settimeout(timeout)
        raw, _ = self.listening.accept()
        return (Channel(connector, chosen, timeout=timeout),
                Channel(raw, chosen, timeout=timeout))


class Channels(ChannelPair, unittest.TestCase):

    def test_one_frame_in_one_frame_out_with_boundaries_preserved(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        first = hello(11)
        second = protocol.make(protocol.STOP_REQUEST, reason="closed_by_supervisor")
        sender.send(first)
        sender.send(second)
        self.assertEqual(receiver.recv(), first)
        self.assertEqual(receiver.recv(), second)

    def test_a_peer_that_closes_is_eof_and_never_a_success(self):
        sender, receiver = self.pair()
        self.addCleanup(receiver.close)
        sender.close()
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "unexpected_eof")

    def test_an_ancillary_descriptor_is_refused_before_normalization(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        descriptor = os.open(os.devnull, os.O_RDONLY)
        self.addCleanup(os.close, descriptor)
        sender.send_with_descriptor(protocol.encode(hello(12)), descriptor)
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "unexpected_descriptor")

    def test_a_datagram_beyond_the_bound_is_reported_as_oversized(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        sender.send_probe(b"x" * (protocol.MAX_FRAME_BYTES + 1))
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "oversized")

    def test_sending_beyond_the_probe_bound_is_refused_locally(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        for raw in (b"", b"x" * (protocol.MAX_PROBE_BYTES + 1), "text"):
            with self.assertRaises(ProtocolError, msg=repr(raw)[:20]):
                sender.send_raw(raw)
        with self.assertRaises(ProtocolError):
            sender.send_probe(b"x", declared=protocol.MAX_PROBE_BYTES + 1)

    def test_no_frame_within_the_bound_is_an_explicit_timeout(self):
        sender, receiver = self.pair(timeout=0.2)
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "timeout")


class StreamFallback(ChannelPair, unittest.TestCase):
    """The documented downgrade: SO_PEERCRED plus a bounded length prefix."""

    def setUp(self):
        ChannelPair.setUp(self)

    def select(self):
        return transport.Transport("stream", socket.SOCK_STREAM, True,
                                   True, True, "test downgrade")

    def test_coalesced_writes_are_re_framed_and_never_joined(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        first, second = hello(21), hello(22)
        raw_first, raw_second = protocol.encode(first), protocol.encode(second)
        # One write carrying two frames: a byte stream has no message
        # boundaries, so only the prefix can restore them.
        sender._conn.sendall(protocol.length_prefix(len(raw_first)) + raw_first
                             + protocol.length_prefix(len(raw_second)) + raw_second)
        self.assertEqual(receiver.recv(), first)
        self.assertEqual(receiver.recv(), second)

    def test_a_frame_cut_in_half_is_completed_not_guessed(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        frame = hello(23)
        raw = protocol.encode(frame)
        sender._conn.sendall(protocol.length_prefix(len(raw)) + raw[:5])
        sender._conn.sendall(raw[5:])
        self.assertEqual(receiver.recv(), frame)

    def test_a_peer_that_closes_mid_frame_is_truncated(self):
        sender, receiver = self.pair()
        self.addCleanup(receiver.close)
        raw = protocol.encode(hello(24))
        sender._conn.sendall(protocol.length_prefix(len(raw)) + raw[:5])
        sender.close()
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "truncated")

    def test_a_declared_length_beyond_the_bound_never_reaches_the_read(self):
        sender, receiver = self.pair()
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        sender._conn.sendall(protocol.LENGTH_PREFIX.pack(
            protocol.MAX_FRAME_BYTES + 1) + b"x")
        with self.assertRaises(ProtocolError) as caught:
            receiver.recv()
        self.assertEqual(caught.exception.reason, "oversized")


if __name__ == "__main__":
    unittest.main()
