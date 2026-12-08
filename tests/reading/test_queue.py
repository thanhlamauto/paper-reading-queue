from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from papers.sources import arxiv
from reading import service
from reading.models import QueueItem

pytestmark = pytest.mark.django_db
FIX = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def metas():
    return arxiv.parse_feed((FIX / "arxiv_search_transformer.xml").read_text())


@pytest.fixture
def enqueued(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "enqueue_card", lambda paper_id: calls.append(paper_id) or service.Paper.objects.filter(pk=paper_id).update(card_status="pending"))
    return calls


@pytest.fixture
def lam():
    return User.objects.create_user("lam", password="x")


def test_add_twice_keeps_one_item(lam, metas, enqueued):
    service.add_to_queue(lam, metas[0])
    service.add_to_queue(lam, metas[0])
    assert QueueItem.objects.filter(user=lam).count() == 1


def test_add_enqueues_card_only_once_per_paper(lam, metas, enqueued):
    an = User.objects.create_user("an", password="x")
    service.add_to_queue(lam, metas[0])
    service.add_to_queue(an, metas[0])
    assert len(enqueued) == 1


def test_filter_by_status(client, lam, metas, enqueued):
    a = service.add_to_queue(lam, metas[0])
    service.add_to_queue(lam, metas[1])
    a.status = "done"
    a.save()
    client.force_login(lam)
    html = client.get(reverse("reading:list") + "?status=done").content.decode()
    assert "Attention Is All You Need" in html
    assert "An Image is Worth" not in html


def test_set_status_rejects_unknown_value(client, lam, metas, enqueued):
    item = service.add_to_queue(lam, metas[0])
    client.force_login(lam)
    url = reverse("reading:set_status", args=[item.pk])
    assert client.post(url, {"status": "finished"}).status_code == 400
    assert client.post(url, {"status": "skimmed"}).status_code == 200
    item.refresh_from_db()
    assert item.status == "skimmed"


def test_user_cannot_see_others_queue(client, lam, metas, enqueued):
    item = service.add_to_queue(lam, metas[0])
    an = User.objects.create_user("an", password="x")
    client.force_login(an)
    assert "Attention Is All You Need" not in client.get(reverse("reading:list")).content.decode()
    assert client.post(reverse("reading:set_status", args=[item.pk]), {"status": "done"}).status_code == 404
