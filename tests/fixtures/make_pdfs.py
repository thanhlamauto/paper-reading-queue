"""Builds the test PDFs (the sandbox cannot download arXiv). Run: uv run python tests/fixtures/make_pdfs.py"""
from pathlib import Path

import pymupdf as fitz

HERE = Path(__file__).parent
PAGES = [
    "Attention Is All You Need\nAshish Vaswani et al.\nAbstract. We propose the Transformer, based solely on attention mechanisms. " * 2,
    "3 Model Architecture\nThe encoder maps an input sequence to a sequence of continuous representations z with shape B x N x d_model, d_model = 512. "
    "Multi-head attention uses h = 8 heads with d_k = d_v = 64. The feed-forward network has inner dimension d_ff = 2048.",
    "6 Results\nTable 2: BLEU scores on WMT 2014 English-to-German and English-to-French. Transformer (big) 28.4 41.8. "
    "BLEU measures n-gram overlap with reference translations; higher is better.",
]


def text_pdf(path: Path) -> None:
    doc = fitz.open()
    for text in PAGES:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=11)
    doc.save(path)


def image_only_pdf(src: Path, path: Path) -> None:
    """Render the first page to a picture so the PDF has no text layer."""
    pix = fitz.open(src)[0].get_pixmap(dpi=20)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    doc.save(path)


if __name__ == "__main__":
    text_pdf(HERE / "attention.pdf")
    image_only_pdf(HERE / "attention.pdf", HERE / "scanned.pdf")
