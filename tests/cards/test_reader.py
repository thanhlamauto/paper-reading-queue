from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from cards import views as card_views
from cards.answer import answer_question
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


@pytest.fixture(autouse=True)
def answer_now(monkeypatch):
    """The worker answers at once, as if the queue ran inline."""
    monkeypatch.setattr(card_views, "enqueue_answer", answer_question)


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
    assert "/read/#page=1" in html  # a page citation opens the paper at that page
    assert "B x N x 512" in html
    assert "Slides for the meeting" in html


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


def test_ask_is_queued_and_polled_until_answered(client, lam, ready_paper, monkeypatch):
    queued = []
    monkeypatch.setattr(card_views, "enqueue_answer", queued.append)
    html = client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "How many heads?"}).content.decode()
    q = Question.objects.get()
    assert queued == [q.pk] and q.status == "pending"
    poll = reverse("cards:question", args=[ready_paper.arxiv_id, q.pk])
    assert f'hx-get="{poll}"' in html and "Reading the paper" in html
    FakeLLM.install({"reader's question": {"answer": [{"text": "Eight.", "source_page": 2}], "found_in_paper": True}})
    answer_question(q.pk)
    html = client.get(poll).content.decode()
    assert "Eight." in html and "hx-get" not in html


def test_answering_twice_does_not_call_the_model_again(lam, ready_paper):
    fake = FakeLLM.install({"reader's question": {"answer": [{"text": "Eight.", "source_page": 2}], "found_in_paper": True}})
    q = Question.objects.create(user=lam, paper=ready_paper, text="How many heads?", status="pending")
    answer_question(q.pk)
    calls = len(fake.prompts)
    answer_question(q.pk)
    assert len(fake.prompts) == calls


def test_a_question_whose_worker_died_shows_as_failed(client, lam, ready_paper):
    q = Question.objects.create(user=lam, paper=ready_paper, text="Why?", status="pending")
    Question.objects.filter(pk=q.pk).update(created_at=timezone.now() - timedelta(minutes=10))
    html = client.get(reverse("cards:question", args=[ready_paper.arxiv_id, q.pk])).content.decode()
    assert "could not answer" in html
    assert Question.objects.get(pk=q.pk).status == "failed"


def test_only_the_asker_can_poll_a_question(client, lam, ready_paper):
    other = User.objects.create_user("bao", password="x")
    q = Question.objects.create(user=other, paper=ready_paper, text="Why?", status="pending")
    r = client.get(reverse("cards:question", args=[ready_paper.arxiv_id, q.pk]))
    assert r.status_code == 404


def test_ask_has_a_daily_limit(client, lam, ready_paper, settings):
    settings.ASK_DAILY_LIMIT = 2
    FakeLLM.install({"reader's question": {"answer": [{"text": "Eight.", "source_page": 2}], "found_in_paper": True}})
    for _ in range(2):
        client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "How many heads?"})
    html = client.post(reverse("cards:ask", args=[ready_paper.arxiv_id]), {"question": "Again?"}).content.decode()
    assert "daily limit" in html
    assert Question.objects.count() == 2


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
    html = client.get(reverse("explore") + "?view=summarized").content.decode()
    assert ready_paper.title in html
    assert "thumbs/" in html
    assert "Save to read later" in html


def test_explore_empty_state(client):
    assert "Nothing to explore yet" in client.get(reverse("explore")).content.decode()


def test_a_spent_daily_quota_says_so_instead_of_try_again(lam, ready_paper, monkeypatch):
    from cards import answer
    from llm.base import LLMQuotaExhausted

    class Spent:
        def complete_json(self, *a, **k):
            raise LLMQuotaExhausted("GenerateRequestsPerDayPerProjectPerModel-FreeTier")

    monkeypatch.setattr(answer, "get_llm", lambda: Spent())
    q = Question.objects.create(user=lam, paper=ready_paper, text="Summarize", status="pending")
    answer_question(q.pk)
    q.refresh_from_db()
    assert q.status == "failed" and q.error == answer.QUOTA_SPENT
