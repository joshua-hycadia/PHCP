# Copyright (c) 2026 Hycadia Pty Ltd
# SPDX-License-Identifier: MIT

"""Keep a report or annotation separate from the model it describes."""

import errno
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import ModelError


def check_paths(model, report=None, annotation=None):
    seen = []
    for name in (model, report, annotation):
        if not name:
            continue
        path = Path(name).resolve()
        for other in seen:
            if path == other or (path.exists() and other.exists() and path.samefile(other)):
                raise ModelError('MODEL, REPORT AND ANNOTATION NEED DIFFERENT FILES: %s' % name)
        seen.append(path)


@contextmanager
def atomic_write(name, mode='w', **options):
    """Finish writing beside the destination before replacing it."""
    path = Path(name).resolve()
    if path.is_dir():
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), name)
    tmp = tempfile.NamedTemporaryFile(mode, dir=path.parent, delete=False, **options)
    try:
        with tmp:
            yield tmp
            tmp.flush()
            os.fsync(tmp.fileno())
        if path.exists():
            shutil.copymode(path, tmp.name)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def save_model(name, text, encoding, newline=None):
    path = Path(name)
    if path.exists():
        backup = path.with_name(path.name + '.bak')
        if backup.is_symlink():
            raise OSError(errno.EINVAL, 'Backup is a symbolic link', str(backup))
        check_paths(path, backup)
        with path.open('rb') as src, atomic_write(backup, 'wb') as dst:
            shutil.copyfileobj(src, dst)
    with atomic_write(path, encoding=encoding, errors='surrogateescape', newline=newline) as dst:
        dst.write(text)
