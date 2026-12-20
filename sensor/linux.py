"""External sensors for ONE fixed workload. No arbitrary process attachment."""
import ctypes as ct
import errno
import os
import select
import socket
import struct
import time
from contextlib import contextmanager

# inotify(7), single-file watch, no path or payload copied from the workload
MODIFY, CLOSE_WRITE, OVERFLOW, IGNORED = 2, 8, 0x4000, 0x8000


@contextmanager
def watch(path):
    lib = ct.CDLL(None, use_errno=True)
    fd = lib.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0:
        raise OSError(ct.get_errno(), "inotify_init1")
    try:
        if lib.inotify_add_watch(fd, os.fsencode(path), MODIFY | CLOSE_WRITE) < 0:
            raise OSError(ct.get_errno(), "inotify_add_watch")
        yield fd
    finally:
        os.close(fd)


def drain(fd):
    seen = 0
    while True:
        try:
            buf = os.read(fd, 16384)
        except BlockingIOError:
            return seen
        if not buf:
            raise RuntimeError("inotify closed")
        offset = 0
        while offset < len(buf):
            _, mask, _, size = struct.unpack_from("iIII", buf, offset)
            if mask & (OVERFLOW | IGNORED):
                raise RuntimeError("watch lost")
            seen |= mask
            offset += 16 + size


class Notice(ct.Structure):
    _fields_ = [("id", ct.c_uint64), ("pid", ct.c_uint32), ("flags", ct.c_uint32),
                ("nr", ct.c_int), ("arch", ct.c_uint32), ("ip", ct.c_uint64),
                ("args", ct.c_uint64 * 6)]


class Reply(ct.Structure):
    _fields_ = [("id", ct.c_uint64), ("val", ct.c_int64),
                ("error", ct.c_int32), ("flags", ct.c_uint32)]


def deny_probe(sock, child, on_ready):
    """Return observation time on a real kernel notification, else None.

    Only the static probe transfers a listener. No reads of process memory.
    Never continue a syscall or act on behalf of the worker.
    """
    sock.settimeout(3)
    tag, fds, flags, _ = socket.recv_fds(sock, 1, 1)
    if tag != b"L" or len(fds) != 1 or flags & socket.MSG_CTRUNC:
        for fd in fds:
            os.close(fd)
        raise RuntimeError("missing listener")
    listener = fds[0]
    try:
        p = select.poll()
        p.register(listener, select.POLLIN)
        on_ready()
        ready = p.poll(3000)
        if not ready:
            raise TimeoutError("probe timeout")
        events = ready[0][1]
        if not events & select.POLLIN:
            if events & select.POLLHUP and child.wait(timeout=2) == 0:
                return None
            raise RuntimeError("listener failed")
        lib = ct.CDLL("libseccomp.so.2")
        nr = lib.seccomp_syscall_resolve_name(b"ftruncate")
        request, response = ct.POINTER(Notice)(), ct.POINTER(Reply)()
        if lib.seccomp_notify_alloc(ct.byref(request), ct.byref(response)):
            raise RuntimeError("notify allocation")
        try:
            if lib.seccomp_notify_receive(listener, request):
                raise RuntimeError("notify receive")
            seen = time.monotonic_ns()
            item = request.contents
            if (item.nr != nr or item.arch != 0xc000003e or
                    item.args[0] != 3 or item.args[1] != 0 or item.flags):
                raise RuntimeError("probe does not match the fixed contract")
            response.contents.id = item.id
            response.contents.val = response.contents.flags = 0
            response.contents.error = -errno.EPERM
            if lib.seccomp_notify_respond(listener, response):
                raise RuntimeError("notify reply")
            return seen
        finally:
            lib.seccomp_notify_free(request, response)
    finally:
        os.close(listener)
