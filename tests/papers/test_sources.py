from datetime import date
from pathlib import Path

import pytest

from papers import pdf_text
from papers.models import Paper
from papers.sources import arxiv

FIX = Path(__file__).parent.parent / "fixtures"


def test_parse_feed_reads_ids_titles_and_pdf_urls():
    metas = arxiv.parse_feed((FIX / "arxiv_search_transformer.xml").read_text())
    assert len(metas) == 2
    first = metas[0]
    assert first.arxiv_id == "1706.03762"
    assert first.title == "Attention Is All You Need"
    assert first.pdf_url.endswith(".pdf")
    assert first.authors[:2] == ["Ashish Vaswani", "Noam Shazeer"]
    assert first.published == date(2017, 6, 12)
    assert "cs.CL" in first.categories


@pytest.mark.django_db
def test_from_meta_is_idempotent():
    meta = arxiv.parse_feed((FIX / "arxiv_search_transformer.xml").read_text())[0]
    a = Paper.from_meta(meta)
    b = Paper.from_meta(meta)
    assert a.pk == b.pk
    assert Paper.objects.count() == 1
    assert a.card_status == "none"


def test_extract_returns_pages():
    pages = pdf_text.extract(str(FIX / "attention.pdf"))
    assert len(pages) == 3
    assert "Attention Is All You Need" in pages[0]


def test_extract_raises_on_image_only_pdf():
    with pytest.raises(pdf_text.NoTextLayer):
        pdf_text.extract(str(FIX / "scanned.pdf"))


def test_normalize_id_strips_version_and_url():
    assert arxiv.normalize_id("https://arxiv.org/abs/1706.03762") == "1706.03762"
    assert arxiv.normalize_id("https://arxiv.org/pdf/1706.03762v7") == "1706.03762"
    assert arxiv.normalize_id("1706.03762v2") == "1706.03762"
    assert arxiv.normalize_id("https://example.com/x") is None
