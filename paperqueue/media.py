"""Serve uploaded and rendered files with HTTP Range support, so a browser can seek in a video.

django.views.static.serve always answers 200 with the whole file. Browsers then can't jump to a later
point in an MP4, because seeking asks for a byte range (206 Partial Content).
"""

import mimetypes
import posixpath
import re
from pathlib import Path

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404, HttpResponse
from django.utils._os import safe_join
from django.views.static import serve

RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
CHUNK = 64 * 1024


def _chunks(f, start, length):
    f.seek(start)
    left = length
    try:
        while left > 0:
            data = f.read(min(CHUNK, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        f.close()


# Paper PDFs, thumbnails and overview videos are public, as the papers are. Experiment files belong to one
# team. Anything else under media/ is not served.
PUBLIC = ("pdfs/", "thumbs/", "videos/")
TEAM_ONLY = ("experiments/", "artifacts/")


def _allowed(request, path: str) -> bool:
    if path.startswith(PUBLIC):
        return True
    if not request.user.is_authenticated:
        return False
    if path.startswith("experiments/"):
        from experiments.models import ExperimentFile

        return ExperimentFile.objects.filter(file=path, experiment__team__memberships__user=request.user).exists()
    if path.startswith("artifacts/"):
        from research.models import Artifact

        return Artifact.objects.filter(file=path, team__memberships__user=request.user).exists()
    return False


def media(request, path):
    document_root = settings.MEDIA_ROOT
    path = posixpath.normpath(path).lstrip("/")
    if not _allowed(request, path):
        raise Http404
    header = request.headers.get("Range", "").strip()
    if not header:
        response = serve(request, path, document_root=document_root)
        response["Accept-Ranges"] = "bytes"
        return response
    try:
        full = Path(safe_join(str(document_root), path))
    except SuspiciousFileOperation:
        raise Http404 from None
    if not full.is_file():
        raise Http404
    size = full.stat().st_size
    m = RANGE.match(header)
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return _unsatisfiable(size)
    first, last = m.group(1), m.group(2)
    if first == "":  # suffix range: the last N bytes
        start, end = max(size - int(last), 0), size - 1
    else:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        return _unsatisfiable(size)
    length = end - start + 1
    ctype = mimetypes.guess_type(str(full))[0] or "application/octet-stream"
    response = FileResponse(
        _chunks(full.open("rb"), start, length), status=206, content_type=ctype
    )
    response["Content-Length"] = str(length)
    response["Content-Range"] = f"bytes {start}-{end}/{size}"
    response["Accept-Ranges"] = "bytes"
    return response


def _unsatisfiable(size):
    response = HttpResponse(status=416)
    response["Content-Range"] = f"bytes */{size}"
    return response
