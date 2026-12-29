"""Audio file helpers used by core code and by the music plugin.

Safe renaming (never replaces another file) and the list of audio endings.
"""
import ctypes
import errno
import os
import time

AUDIO_EXTENSIONS = ('.mp3', '.wav', '.ogg', '.m4a', '.webm')

NO_SAFE_RENAME = ('This storage cannot rename a file without risking another one, '
                  'so nothing was changed.')


class NoSafeRename(OSError):
    """Neither a hard link nor a no-replace rename works here."""

    def __init__(self):
        super().__init__(errno.EOPNOTSUPP, NO_SAFE_RENAME)


class OldNameLeft(OSError):
    """The new name is made; the old one could not be removed."""


def rename_no_replace(dir_fd, old, new):
    """Rename inside one folder; FileExistsError instead of ever replacing anything."""
    try:
        # link + unlink of the old name is a rename that cannot clobber
        os.link(old, new, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError:
        # no hard links (the volume, or another user's file): ask the kernel not to replace
        _rename_noreplace_syscall(dir_fd, old, new)
        return
    try:
        os.unlink(old, dir_fd=dir_fd)  # the file itself stays, under its new name
    except OSError as e:
        raise OldNameLeft(e.errno, e.strerror, old) from e


def _rename_noreplace_syscall(dir_fd, old, new):
    renameat2 = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
    if renameat2 is not None:
        if renameat2(dir_fd, os.fsencode(old), dir_fd, os.fsencode(new), 1) == 0:  # RENAME_NOREPLACE
            return
        code = ctypes.get_errno()
        if code not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
            raise OSError(code, os.strerror(code), new)
    # never "look, then rename": another writer could take the name in between
    raise NoSafeRename()


def deleted_name(name, taken):
    """A name of its own for a deleted file: name.<time>-<n>.deleted."""
    stamp, number = int(time.time()), 1
    while taken(f'{name}.{stamp}-{number}.deleted'):
        number += 1
    return f'{name}.{stamp}-{number}.deleted'
