import os

from django.core.files.base import ContentFile
from django.core.files.storage import Storage

from papers.localfile import local_path


class BucketLike(Storage):
    """A storage with no local paths, like a cloud bucket."""

    def __init__(self):
        self.files = {}

    def _save(self, name, content):
        self.files[name] = content.read()
        return name

    def _open(self, name, mode="rb"):
        return ContentFile(self.files[name], name=name)

    def exists(self, name):
        return name in self.files


def test_local_path_copies_bucket_files_down_and_cleans_up():
    from django.db.models.fields.files import FieldFile, FileField

    st = BucketLike()
    name = st.save("pdfs/x.pdf", ContentFile(b"%PDF-1.4 hi"))
    f = FieldFile(None, FileField(storage=st), name)
    with local_path(f) as p, open(p, "rb") as fh:
        assert fh.read() == b"%PDF-1.4 hi" and p.endswith(".pdf")
    assert not os.path.exists(p)
