import pymupdf


class NoTextLayer(Exception):
    """The PDF is a scan: it has pictures of pages but no text to read."""


def extract(path: str) -> list[str]:
    """Return the text of each page, in order."""
    with pymupdf.open(path) as doc:
        pages = [page.get_text() for page in doc]
    if sum(len(p.strip()) for p in pages) < 200:
        raise NoTextLayer("This PDF has no extractable text")
    return pages
