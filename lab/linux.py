"""One fixed Linux canary, never a general command runner."""
import ctypes as ct
import errno
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent

# Native libseccomp resolves syscall numbers and rejects foreign architectures.
# This intentionally narrow list only supports the static test process.
ALLOWED = """
sendmsg seccomp prctl ftruncate read write close openat newfstatat fstat statx lseek access faccessat faccessat2
getuid geteuid getgid getegid getpid gettid getppid
brk mmap mprotect munmap madvise arch_prctl set_tid_address set_robust_list rseq
rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack prlimit64 getrandom readlink
readlinkat uname clock_gettime futex exit exit_group execve
""".split()


def filter_bpf(fd):
    lib = ct.CDLL("libseccomp.so.2")
    ptr, uint, num = ct.c_void_p, ct.c_uint32, ct.c_int
    lib.seccomp_init.argtypes = [uint]
    lib.seccomp_init.restype = ptr
    lib.seccomp_release.argtypes = [ptr]
    lib.seccomp_release.restype = None
    lib.seccomp_syscall_resolve_name.argtypes = [ct.c_char_p]
    lib.seccomp_rule_add.argtypes = [ptr, uint, num, ct.c_uint]
    lib.seccomp_export_bpf.argtypes = [ptr, num]
    ctx = lib.seccomp_init(0x00050000 | errno.EPERM)  # SCMP_ACT_ERRNO
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    try:
        for name in ALLOWED:
            nr = lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0) != 0:
                raise RuntimeError("unsupported seccomp rule: " + name)
        if lib.seccomp_export_bpf(ctx, fd) != 0:
            raise RuntimeError("seccomp_export_bpf failed")
        os.lseek(fd, 0, os.SEEK_SET)
    finally:
        lib.seccomp_release(ctx)


def build(target):
    if os.getuid() == 0 or os.geteuid() == 0:
        raise RuntimeError("Run as an ordinary non-root user")
    if os.uname().machine != "x86_64" or os.uname().sysname != "Linux":
        raise RuntimeError("Canary profile tested on Linux x86_64 only")
    subprocess.run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-I", str(target.parent), "-o", str(target), str(HERE / "probe.c")], check=True, timeout=30)


def launch(root, mounts, mode, control):
    """No fallback. No user commands, inherited host paths or real inputs."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("bubblewrap missing")
    with tempfile.TemporaryFile() as profile:
        filter_bpf(profile.fileno())
        args = [bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc",
                "--unshare-uts", "--as-pid-1", "--die-with-parent", "--new-session",
                "--cap-drop", "ALL", "--clearenv", "--ro-bind", str(root), "/"]
        args += mounts
        if mode in {"mutate", "open-only"}:
            args += ["--bind", str(root / "protected/marker"), "/protected/marker"]
        args += ["--seccomp", str(profile.fileno()), "--", "/probe", mode]
        return subprocess.Popen(args, stdin=control, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, close_fds=True,
                                env={}, pass_fds=(profile.fileno(),))
