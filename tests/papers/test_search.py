from datetime import date
from pathlib import Path

import httpx
import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from papers import search_service, views
from papers.models import PaperMeta
from papers.sources import arxiv, openalex
from reading.models import QueueItem

FIX = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def metas():
    return arxiv.parse_feed((FIX / "arxiv_search_transformer.xml").read_text())


def _m(aid, title="T", sources=("arXiv",), citations=None, published=None, abstract=""):
    return PaperMeta(arxiv_id=aid, title=title, authors=[], abstract=abstract, pdf_url="", published=published,
                     citations=citations, sources=list(sources))


def test_arxiv_query_requires_every_word_and_keeps_phrases():
    q = arxiv.build_query('diffusion "vision transformer"', ml_only=False)
    assert q == '(all:diffusion AND all:"vision transformer")'


def test_arxiv_query_adds_ml_categories_and_date():
    q = arxiv.build_query("lora", since=date(2026, 11, 1))
    assert "cat:cs.LG OR" in q and "submittedDate:[202611010000 TO" in q


def test_merge_dedupes_and_combines_sources_and_citations():
    a = [_m("1706.03762", "Attention", ("arXiv",))]
    s2 = [_m("1706.03762", "attention", ("Semantic Scholar",), citations=150000), _m("1810.04805", "BERT", ("Semantic Scholar",), citations=90000)]
    papers, score = search_service.merge([a, s2])
    by_id = {m.arxiv_id: m for m in papers}
    assert len(papers) == 2
    assert by_id["1706.03762"].title == "Attention"  # arXiv's details win
    assert by_id["1706.03762"].sources == ["arXiv", "Semantic Scholar"]
    assert by_id["1706.03762"].citations == 150000
    assert score["1706.03762"] > score["1810.04805"]  # found by two engines


def test_order_newest_and_most_cited():
    papers = [_m("1", published=date(2020, 1, 1), citations=5), _m("2", published=date(2026, 11, 30), citations=1), _m("3", citations=99)]
    score = {"1": 0.1, "2": 0.1, "3": 0.1}
    assert [m.arxiv_id for m in search_service.order(papers, score, "newest", set())] == ["2", "1", "3"]
    assert [m.arxiv_id for m in search_service.order(papers, score, "cited", set())] == ["3", "1", "2"]


def test_reader_fields_break_ties_in_relevance():
    papers = [_m("1", abstract="text"), _m("2", abstract="image classification")]
    ranked = search_service.order(papers, {"1": 0.02, "2": 0.02}, "relevance", {"image classification"})
    assert ranked[0].arxiv_id == "2"


def test_short_name_finds_the_well_cited_original():
    """Searching "REPA": arXiv lists follow-ups first and the original 9th; citations lift the original."""
    names = ["U-REPA", "AG-REPA", "REPA federated", "REPA-E", "REPA-G", "MG-REPA", "REPA works until", "MIDI-REPA", "REPA Russian", "Representation Alignment for Generation"]
    cites = [60, 3, 40, 291, 10, 0, 30, 1, 5, 979]
    papers = [_m(str(i), t, citations=c) for i, (t, c) in enumerate(zip(names, cites, strict=True))]
    # OpenAlex also lists the follow-ups (not the original) near the top, as it did on the live site.
    openalex_list = [_m("3", sources=("OpenAlex",)), _m("0", sources=("OpenAlex",)), _m("6", sources=("OpenAlex",))]
    merged, score = search_service.merge([papers, openalex_list])
    ranked = search_service.order(merged, score, "relevance", set())
    assert ranked[0].title == "Representation Alignment for Generation"


def test_typed_arxiv_id_comes_first(monkeypatch):
    monkeypatch.setattr(search_service.arxiv, "search", lambda *a, **k: [_m("9999.00001")])
    monkeypatch.setattr(search_service.arxiv, "fetch", lambda a: _m(a, "REPA paper", sources=()))
    monkeypatch.setattr(search_service.semantic_scholar, "search", lambda *a, **k: [])
    monkeypatch.setattr(search_service.openalex, "search", lambda *a, **k: [])
    monkeypatch.setattr(search_service.openalex, "citations", lambda ids: {"9999.00001": 50000})
    found = search_service.search("https://arxiv.org/abs/2410.06940")
    assert found.papers[0].arxiv_id == "2410.06940"
    assert found.papers[0].sources == ["arXiv"]


def test_citations_are_filled_from_openalex(monkeypatch):
    papers = [_m("2410.06940"), _m("2504.10483", citations=7)]
    monkeypatch.setattr(search_service.openalex, "citations", lambda ids: {"2410.06940": 979, "2504.10483": 291})
    search_service._add_citations(papers)
    assert [m.citations for m in papers] == [979, 7]


def test_openalex_parse_keeps_arxiv_works_and_rebuilds_abstract():
    data = {"results": [
        {"title": "Paper A", "ids": {"arxiv": "https://arxiv.org/abs/2610.05062"}, "publication_date": "2026-10-06",
         "cited_by_count": 2, "authorships": [{"author": {"display_name": "Ann Lee"}}],
         "abstract_inverted_index": {"world": [1], "Hello": [0]}},
        {"title": "Journal only", "ids": {}, "locations": [{"landing_page_url": "https://doi.org/x"}]},
    ]}
    [m] = openalex.parse(data)
    assert (m.arxiv_id, m.abstract, m.citations, m.authors) == ("2610.05062", "Hello world", 2, ["Ann Lee"])


def _patch_sources(monkeypatch, metas, s2=None, oa=None):
    monkeypatch.setattr(search_service.arxiv, "search", lambda *a, **k: [_m(m.arxiv_id, m.title, ("arXiv",), published=m.published, abstract=m.abstract) for m in metas])
    monkeypatch.setattr(search_service.semantic_scholar, "search", s2 or (lambda *a, **k: []))
    monkeypatch.setattr(search_service.openalex, "search", oa or (lambda *a, **k: []))
    monkeypatch.setattr(search_service.openalex, "citations", lambda ids: {})


@pytest.mark.django_db
def test_search_view_renders_merged_results(client, metas, monkeypatch):
    _patch_sources(monkeypatch, metas, s2=lambda *a, **k: [_m("2106.09685", "LoRA: Low-Rank Adaptation", ("Semantic Scholar",), citations=12000)])
    html = client.get(reverse("papers:search") + "?q=transformer").content.decode()
    assert "Attention Is All You Need" in html
    assert "LoRA: Low-Rank Adaptation" in html
    assert "Cited 12000 times" in html


@pytest.mark.django_db
def test_search_view_notes_a_source_that_is_down(client, metas, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    _patch_sources(monkeypatch, metas, s2=boom)
    html = client.get(reverse("papers:search") + "?q=transformer").content.decode()
    assert "Attention Is All You Need" in html
    assert "Semantic Scholar could not be reached" in html


@pytest.mark.django_db
def test_search_view_shows_error_when_all_sources_are_down(client, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    for src in ("arxiv", "semantic_scholar", "openalex"):
        monkeypatch.setattr(getattr(search_service, src), "search", boom)
    html = client.get(reverse("papers:search") + "?q=transformer").content.decode()
    assert "None of the search engines could be reached" in html


@pytest.mark.django_db
def test_search_view_passes_sort_date_and_ml_filter(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(search_service, "search", lambda q, **k: seen.update(k) or search_service.SearchResult())
    client.get(reverse("papers:search") + "?q=lora&sort=newest&since=month&sent=1")
    assert seen["sort"] == "newest" and seen["since"] == "month" and seen["ml_only"] is False
    client.get(reverse("papers:search") + "?q=lora")
    assert seen["ml_only"] is True


@pytest.mark.django_db
@pytest.mark.parametrize("link", ["https://arxiv.org/abs/1706.03762", "https://arxiv.org/pdf/1706.03762v7"])
def test_import_accepts_abs_and_pdf_urls(client, metas, monkeypatch, link):
    monkeypatch.setattr(views.arxiv, "fetch", lambda arxiv_id: metas[0] if arxiv_id == "1706.03762" else None)
    monkeypatch.setattr("reading.service.enqueue_card", lambda pk: None)
    user = User.objects.create_user("lam", password="x")
    client.force_login(user)
    response = client.post(reverse("papers:import"), {"arxiv": link})
    assert response.status_code == 302
    assert QueueItem.objects.get(user=user).paper.arxiv_id == "1706.03762"


@pytest.mark.django_db
def test_import_rejects_non_arxiv_url(client):
    client.force_login(User.objects.create_user("lam", password="x"))
    html = client.post(reverse("papers:import"), {"arxiv": "https://example.com/paper.pdf"}).content.decode()
    assert "Only arXiv links are supported" in html
