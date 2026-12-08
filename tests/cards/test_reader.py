import json
from pathlib import Path

import httpx
import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from cards.build import build_card
from cards.models import Question
from llm import retry as retry_mod
from llm.fake import FakeLLM
from papers.sources import semantic_scholar

from .test_build import load, make_paper

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(retry_mod.time, "sleep", lambda s: None)


@pytest.fixture
def ready_paper():
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    paper.refresh_from_db()
    return paper


@pytest.fixture
def lam(client):
    user = User.objects.create_user("lam", password="x")
    client.force_login(user)
    return user


def test_overview_keeps_only_cited_paragraphs_and_sections(ready_paper):
    sections = ready_paper.summary["overview"]
    assert [s["heading"] for s in sections] == ["Why recurrence was the bottleneck", "Attention only"]
    assert len(sections[0]["paragraphs"]) == 1


def test_overview_page_has_article_pdf_and_architecture(client, ready_paper):
    html = client.get(reverse("cards:card", args=[ready_paper.arxiv_id])).content.decode()
    assert "Why recurrence was the bottleneck" in html
    assert 'class="page-ref cite" data-page="1"' in html
    assert 'id="pdf-frame"' in html
    assert "B x N x 512" in html
    assert "Log in to ask" in html


def test_old_cards_without_overview_still_read_as_article(client, ready_paper):
    ready_paper.summary.pop("overview")
    ready_paper.save()
    html = client.get(reverse("cards:card", args=[ready_paper.arxiv_id])).content.decode()
    assert "What the paper does" in html


def test_thumbnail_is_made_when_card_is_built(ready_paper):
    assert ready_paper.thumbnail
    assert Path(ready_paper.thumbnail.path).read_bytes()[:4] == b"\x89PNG"


def test_ask_answers_from_the_paper_with_pages(client, lam, ready_paper):
    FakeLLM.install({"reader's question": {"answer": [{"text": "It uses 8 heads.", "source_page": 2}, {"text": "Bad page.", "source_page": 77}], "found_in_paper": True}})
    r = client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "How many heads?"})
    html = r.content.decode()
    assert "It uses 8 heads." in html and 'data-page="2"' in html
    assert 'data-page="77"' not in html
    q = Question.objects.get()
    assert q.user == lam and q.found_in_paper


def test_ask_sends_earlier_questions_as_history(client, lam, ready_paper):
    fake = FakeLLM.install({"reader's question": {"answer": [{"text": "Eight.", "source_page": 2}], "found_in_paper": True}})
    client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "How many heads?"})
    client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "And their size?"})
    assert "Q: How many heads?" in fake.prompts[-1]


def test_ask_failure_is_shown_not_raised(client, lam, ready_paper):
    FakeLLM.install({})
    html = client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "Why?"}).content.decode()
    assert "could not answer" in html


def test_ask_needs_login(client, ready_paper):
    r = client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "Why?"})
    assert r.status_code == 302


S2 = {"data": [
    {"citedPaper": {"title": "Neural Machine Translation by Jointly Learning to Align", "year": 2014, "citationCount": 30000, "externalIds": {"ArXiv": "1409.0473"}}},
    {"citedPaper": {"title": "Not on arXiv", "year": 2010, "citationCount": 99999, "externalIds": {"DOI": "x"}}},
    {"citedPaper": {"title": "Layer Normalization", "year": 2016, "citationCount": 10000, "externalIds": {"ArXiv": "1607.06450"}}},
]}


def test_parse_references_keeps_arxiv_most_cited_first():
    refs = semantic_scholar.parse_references(S2)
    assert [r["arxiv_id"] for r in refs] == ["1409.0473", "1607.06450"]


def test_related_is_fetched_once_and_kept(client, lam, ready_paper, monkeypatch):
    calls = []
    monkeypatch.setattr(semantic_scholar, "references", lambda a: calls.append(a) or semantic_scholar.parse_references(S2))
    url = reverse("cards:related", args=[ready_paper.arxiv_id])
    assert "Layer Normalization" in client.get(url).content.decode()
    client.get(url)
    assert len(calls) == 1


def test_related_network_error_is_a_quiet_note(client, ready_paper, monkeypatch):
    def boom(a):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(semantic_scholar, "references", boom)
    html = client.get(reverse("cards:related", args=[ready_paper.arxiv_id])).content.decode()
    assert "could not be reached" in html


def test_explore_lists_ready_papers_with_thumbnail(client, lam, ready_paper):
    html = client.get(reverse("explore")).content.decode()
    assert ready_paper.title in html
    assert "thumbs/" in html
    assert "Save to read later" in html


def test_explore_empty_state(client):
    assert "Nothing to explore yet" in client.get(reverse("explore")).content.decode()
