from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from papers import views
from papers.ranking import rank_papers
from papers.sources import arxiv
from reading.models import QueueItem

FIX = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def metas():
    return arxiv.parse_feed((FIX / "arxiv_search_transformer.xml").read_text())


def test_rank_puts_matching_fields_first(metas):
    ranked = rank_papers(metas, {"image classification"})
    assert ranked[0].arxiv_id == "2010.11929"


def test_rank_keeps_order_for_guest(metas):
    assert [m.arxiv_id for m in rank_papers(metas, set())] == ["1706.03762", "2010.11929"]


@pytest.mark.django_db
def test_search_view_renders_results(client, metas, monkeypatch):
    monkeypatch.setattr(views.arxiv, "search", lambda q, max_results=20: metas)
    html = client.get(reverse("papers:search") + "?q=transformer").content.decode()
    assert "Attention Is All You Need" in html
    assert "An Image is Worth 16x16 Words" in html


@pytest.mark.django_db
def test_search_view_shows_error_when_arxiv_is_down(client, monkeypatch):
    def boom(q, max_results=20):
        raise views.httpx.ConnectError("down")

    monkeypatch.setattr(views.arxiv, "search", boom)
    html = client.get(reverse("papers:search") + "?q=transformer").content.decode()
    assert "arXiv could not be reached" in html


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
