from datetime import datetime, timezone as tz

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.urls import reverse

from feed import x_client
from feed.models import FeedPost, FeedSource
from feed.ranking import rank_posts
from feed.service import extract_arxiv_id, store_posts

pytestmark = pytest.mark.django_db


def test_seed_backend_loads_fixture_without_network(monkeypatch):
    monkeypatch.setattr(x_client, "fetch_recent", lambda *a, **k: pytest.fail("network"))
    call_command("fetch_feed")
    assert FeedPost.objects.count() == 5
    assert FeedSource.objects.count() == 3


def test_fetch_dedupes_posts():
    call_command("fetch_feed")
    call_command("fetch_feed")
    assert FeedPost.objects.count() == 5


def test_x_backend_uses_active_sources(settings, monkeypatch):
    settings.FEED_BACKEND = "x"
    FeedSource.objects.create(handle="lab_a", field="llms")
    FeedSource.objects.create(handle="lab_b", field="llms", active=False)
    seen = {}

    def fake_fetch(handles, since):
        seen["handles"] = handles
        return [{"post_id": "1", "handle": "lab_a", "text": "new https://arxiv.org/abs/2106.09685", "posted_at": "2026-12-02T00:00:00Z"}]

    monkeypatch.setattr(x_client, "fetch_recent", fake_fetch)
    call_command("fetch_feed")
    assert seen["handles"] == ["lab_a"]
    assert FeedPost.objects.get().arxiv_id == "2106.09685"


def test_extracts_arxiv_id_from_link():
    assert extract_arxiv_id("see https://arxiv.org/pdf/2006.11239v2 now") == "2006.11239"
    assert extract_arxiv_id("no paper here") is None


def test_rank_puts_profile_fields_first():
    call_command("fetch_feed")
    ranked = rank_posts(FeedPost.objects.all(), {"diffusion models"})
    assert ranked[0].source.handle == "sample_genmodels"
    rest = [p.posted_at for p in ranked[1:]]
    assert rest == sorted(rest, reverse=True)


def test_x_query_splits_long_handle_lists():
    queries = x_client.build_queries([f"handle_{i:03}" for i in range(60)])
    assert len(queries) > 1
    assert all(len(q) <= 512 for q in queries)


def test_add_to_queue_from_post(client, monkeypatch):
    call_command("fetch_feed")
    client.force_login(User.objects.create_user("lam", password="x"))
    html = client.get(reverse("feed:today")).content.decode()
    assert "Sample post" in html
    assert 'name="arxiv" value="2106.09685"' in html
