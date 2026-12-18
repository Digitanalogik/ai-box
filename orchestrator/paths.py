"""Host-side directory pinning for Stage 1 staging, evidence and output files."""

import os
from collections.abc import Sequence


def pin_directory(
    parts: Sequence[str],
    *,
    root_fd: int | None = None,
    create_mode: int | None = None,
    expected_inodes: tuple[tuple[str, int, int], ...] = (),
) -> int:
    """Return an owned directory fd, walking from / or a borrowed root (I8).

    Only create missing components beyond the pre-flight prefix. Check the
    identity of the opened directory before descending into it (BR-07).
    """
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY) if root_fd is None else os.dup(root_fd)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        for index, name in enumerate(parts):
            if name in ("", ".", "..") or "/" in name:
                raise ValueError("invalid directory component")
            try:
                child = os.open(name, flags, dir_fd=fd)
            except FileNotFoundError:
                if create_mode is None or index < len(expected_inodes):
                    raise
                try:
                    os.mkdir(name, create_mode, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if index < len(expected_inodes):
                st = os.fstat(fd)
                if (name, st.st_dev, st.st_ino) != expected_inodes[index]:
                    raise ValueError("ancestor directory identity changed after pre-flight (I8)")
        return fd
    except BaseException:
        os.close(fd)
        raise
