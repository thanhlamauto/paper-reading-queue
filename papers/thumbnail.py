"""Pick a picture for the explore page: the largest figure on the first pages of the PDF."""
import contextlib

import pymupdf

MIN_AREA = 0.06  # of the page; smaller pictures are logos or icons


def _figure_rects(page) -> list:
    rects = [pymupdf.Rect(info["bbox"]) for info in page.get_image_info()]
    with contextlib.suppress(Exception):  # older PyMuPDF, or drawings it cannot parse
        rects += list(page.cluster_drawings())
    return rects


def render(path: str, max_pages: int = 5) -> bytes:
    """PNG bytes of the largest figure, or of the top of page 1 when there is none."""
    with pymupdf.open(path) as doc:
        best, best_page, best_area = None, None, 0.0
        for page in list(doc)[:max_pages]:
            page_area = page.rect.width * page.rect.height
            for r in _figure_rects(page):
                r = r & page.rect
                area = r.width * r.height / page_area if not r.is_empty else 0
                if area >= MIN_AREA and area > best_area:
                    best, best_page, best_area = r, page, area
        if best is None:
            best_page = doc[0]
            r = best_page.rect
            best = pymupdf.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * 0.42)
        pad = 6
        clip = pymupdf.Rect(best.x0 - pad, best.y0 - pad, best.x1 + pad, best.y1 + pad) & best_page.rect
        zoom = min(2.0, 640 / max(clip.width, 1))
        return best_page.get_pixmap(clip=clip, matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
