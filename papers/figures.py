"""Cut the paper's own figures out of its PDF, with their captions, for the explainer videos.

Figures are found from their captions ("Figure 3: ..."): everything drawn just above a caption belongs
to it. Tables are left out; the video shows results as its own chart.
"""
import re
from pathlib import Path

import pymupdf

from .thumbnail import MIN_AREA, _figure_rects

_CAPTION = re.compile(r"^\s*(Figure|Fig\.)\s*(\d+)\s*[:.]\s*(.*)", re.S | re.I)
REACH = 420  # how far above its caption a figure may start, in PDF points


def _captioned(page) -> list[tuple]:
    """[(rect, 'Figure 2', caption)] for each figure caption on the page."""
    caps = []
    blocks = page.get_text("blocks")
    for x0, y0, x1, y1, text, *_ in blocks:
        m = _CAPTION.match(text)
        if m:
            caps.append((pymupdf.Rect(x0, y0, x1, y1), f"Figure {m.group(2)}", " ".join(m.group(3).split()).split(". ")[0]))
    if not caps:
        return []
    pieces = [r & page.rect for r in _figure_rects(page)]
    pieces = [r for r in pieces if not r.is_empty and r.width * r.height > 400]
    out = []
    for cap, label, caption in caps:
        above = [r for r in pieces if cap.y0 - REACH <= r.y0 and r.y1 <= cap.y0 + 6 and r.x1 > cap.x0 - 40 and r.x0 < cap.x1 + 40]
        if not above:
            continue
        region = pymupdf.Rect(above[0])
        for r in above[1:]:
            region |= r
        # labels set as text around the drawing (sub-figure titles, axis names) belong to it too
        for x0, y0, x1, y1, text, *_ in blocks:
            b = pymupdf.Rect(x0, y0, x1, y1)
            if (len(text) < 120 and b.y0 >= region.y0 - 25 and b.y1 <= cap.y0 + 2
                    and b.x1 > region.x0 - 60 and b.x0 < region.x1 + 60 and b.width < region.width * 1.5):
                region |= b
        if region.width * region.height >= 0.03 * page.rect.width * page.rect.height:
            out.append((region, label, caption))
    return out


def extract(pdf_path: str, out_dir: Path, max_n: int = 3, max_pages: int = 12) -> list[dict]:
    """Up to max_n figures in reading order: [{"path", "label", "caption", "page"}]."""
    out_dir = Path(out_dir)
    found = []  # (page_no, rect, label, caption)
    with pymupdf.open(pdf_path) as doc:
        pages = list(doc)[:max_pages]
        for pno, page in enumerate(pages):
            found += [(pno, r, label, cap) for r, label, cap in _captioned(page)]
        if not found:  # no captions we can read: fall back to the largest pictures
            for pno, page in enumerate(pages):
                area_page = page.rect.width * page.rect.height
                for r in _figure_rects(page):
                    r = r & page.rect
                    if not r.is_empty and MIN_AREA <= r.width * r.height / area_page <= 0.85:
                        found.append((pno, r, "", ""))
            found.sort(key=lambda f: f[1].width * f[1].height, reverse=True)
        chosen = sorted(found[:max_n], key=lambda f: (f[0], f[1].y0))
        figures = []
        for i, (pno, r, label, caption) in enumerate(chosen):
            page = doc[pno]
            pad = 18 if label else 4  # sub-figure titles and axis labels are text set around the drawing
            clip = pymupdf.Rect(r.x0 - pad, r.y0 - pad, r.x1 + pad, r.y1 + 4) & page.rect
            zoom = min(3.0, 1400 / max(clip.width, 1))
            path = out_dir / f"figure{i}.png"
            page.get_pixmap(clip=clip, matrix=pymupdf.Matrix(zoom, zoom)).save(str(path))
            figures.append({"path": str(path), "label": label, "caption": caption, "page": pno + 1})
    return figures
