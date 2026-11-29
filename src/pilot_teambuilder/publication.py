"""Atomic no-overwrite publication on local, removable and network volumes."""

import ctypes
from contextlib import contextmanager, nullcontext
import errno
import os
import sys


def publish_exclusive(staged, destination):
    """Expose a complete staged file atomically, refusing existing destinations.

    Try a hard link first, then the OS's exclusive rename. Never fall back to
    streaming a visible JPEG or a check-then-overwriting POSIX rename.
    Staging must be on the destination volume (all callers stage beside it).
    """
    try:
        os.link(staged, destination)
        return
    except OSError as error:
        if error.errno not in {errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM, errno.EXDEV}:
            raise
    if sys.platform == 'win32':
        os.rename(staged, destination)  # Windows refuses an existing target.
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin':
        # Apple xnu bsd/sys/stdio.h: RENAME_EXCL = 0x4, macOS 10.12+.
        rename = libc.renamex_np
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        args = (os.fsencode(staged), os.fsencode(destination), 0x4)
    elif sys.platform.startswith('linux') and hasattr(libc, 'renameat2'):
        # Linux include/uapi/linux/fs.h: RENAME_NOREPLACE = 1.
        rename = libc.renameat2
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        args = (-100, os.fsencode(staged), -100, os.fsencode(destination), 1)
    else:
        raise OSError(errno.ENOTSUP, 'This volume cannot publish a finished file atomically without replacing an existing file.')
    rename.restype = ctypes.c_int
    if rename(*args):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


@contextmanager
def publication_scope(before_publish=None):
    """Existing callbacks can additionally return a publication context."""
    scope = before_publish() if before_publish is not None else None
    with scope if hasattr(scope, '__enter__') else nullcontext():
        yield
