"""A local path for a stored file, whether storage is the local disk or a cloud bucket."""

import os
import shutil
import tempfile
from contextlib import contextmanager


@contextmanager
def local_path(fieldfile):
    try:
        yield fieldfile.path  # local disk storage
        return
    except NotImplementedError:
        pass  # a bucket: copy it down for the length of the block
    suffix = os.path.splitext(fieldfile.name)[1]
    fd, tmp = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as out, fieldfile.open("rb") as src:
            shutil.copyfileobj(src, out)
        yield tmp
    finally:
        os.unlink(tmp)
