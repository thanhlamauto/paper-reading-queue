import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from papers import explore_feed
from papers.models import Paper, PaperMeta, Trending

pytestmark = pytest.mark.django_db
HF = json.loads((Path(__file__).parents[1] / "fixtures" / "hf_daily_papers.json").read_text())


def meta(aid, title="An alphaXiv paper"):
    return PaperMeta(arxiv_id=aid, title=title, authors=["A. Author"], abstract="Abstract.", pdf_url=f"https://arxiv.org/pdf/{aid}",
                     published=date(2026, 12, 1))


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()


@pytest.fixture
def sources(monkeypatch, settings):
    settings.GEMINI_API_KEY = "test"
    settings.LLM_BACKEND = "gemini"
    calls = {"hf": [], "cards": []}

    def fake_hf(day=None, limit=50):
        calls["hf"].append(day)
        return explore_feed.parse_hf(HF)

    monkeypatch.setattr(explore_feed, "fetch_hf", fake_hf)
    monkeypatch.setattr(explore_feed, "alphaxiv_ids", lambda: ["2612.09999", "2612.05701"])
    monkeypatch.setattr("daily.service.fetch_many", lambda ids: [meta(i) for i in ids])
    monkeypatch.setattr(explore_feed, "enqueue_card", lambda pk: calls["cards"].append(pk))
    return calls


def test_parse_hf_sorts_by_upvotes_and_keeps_summary():
    rows = explore_feed.parse_hf(list(reversed(HF)) + [{"paper": {"id": "not an id", "title": "x"}}])
    assert [r["meta"].arxiv_id for r in rows] == ["2612.05429", "2612.05701"]
    top = rows[0]
    assert top["meta"].title.startswith("Vidu S3") and top["meta"].authors and top["meta"].published == date(2026, 12, 3)
    assert top["upvotes"] == 214 and top["ai_summary"] and top["thumb_url"].endswith("2612.05429.png")
    assert top["github_url"] == "https://github.com/shengshu-ai/Vidu-S3"


def test_refresh_merges_sources_and_starts_a_few_cards(sources):
    stats = explore_feed.refresh(days=2, cards=2)
    assert stats["papers"] == 5  # yesterday: 2 from Hugging Face; today: those 2 plus 1 from alphaXiv and stats["cards"] == 2
    assert len(sources["hf"]) == 2 and sources["hf"][-1] is None  # yesterday by date, then the latest list
    t = {x.paper.arxiv_id: x for x in Trending.objects.all()}
    assert set(t) == {"2612.05429", "2612.05701", "2612.09999"}
    assert t["2612.05701"].sources == ["Hugging Face", "alphaXiv"] and t["2612.05701"].rank == 2
    assert t["2612.09999"].sources == ["alphaXiv"] and t["2612.09999"].rank == 1
    assert t["2612.05429"].last_seen == timezone.localdate() and t["2612.05429"].first_seen == timezone.localdate() - timedelta(days=1)
    assert Paper.objects.filter(card_status="pending").count() == 2
    # the day's budget is spent: a second run starts nothing more
    assert explore_feed.refresh(days=1, cards=2)["cards"] == 0


def test_refresh_survives_source_failures(monkeypatch, settings):
    settings.FIRECRAWL_ENABLED = False

    def boom(day=None, limit=50):
        raise httpx.ConnectError("blocked")

    monkeypatch.setattr(explore_feed, "fetch_hf", boom)
    assert explore_feed.refresh(days=1) == {"hugging_face": 0, "alphaxiv": 0, "papers": 0, "cards": 0}


def test_no_cards_without_a_model_key(sources, settings):
    settings.GEMINI_API_KEY = ""
    assert explore_feed.refresh(days=1, cards=5)["cards"] == 0 and not sources["cards"]


def test_command_runs(sources):
    call_command("refresh_explore", "--days", "1", "--cards", "0")
    assert Trending.objects.count() == 3


def test_explore_shows_trending_without_cards(client, sources):
    explore_feed.refresh(days=1, cards=0)
    page = client.get(reverse("explore")).content.decode()
    assert "Trending in ML research" in page and "Vidu S3" in page and "#1 on Hugging Face" in page
    assert "214 upvotes" in page and "cdn-thumbnails.huggingface.co" in page and "Also on alphaXiv" in page
    assert page.index("Vidu S3") < page.index("An alphaXiv paper")  # both rank 1; upvotes break the tie
    summarized = client.get(reverse("explore") + "?view=summarized").content.decode()
    assert "Vidu S3" not in summarized and "Papers the lab has summarized" in summarized
    assert "Vidu S3" in client.get(reverse("explore") + "?topic=video").content.decode()


def test_build_summary_button_starts_a_card(client, sources, django_user_model):
    explore_feed.refresh(days=1, cards=0)
    client.force_login(django_user_model.objects.create_user("lam"))
    page = client.get(reverse("cards:card", args=["2612.05429"])).content.decode()
    assert "Write the overview" in page
    client.post(reverse("cards:retry", args=["2612.05429"]))
    assert Paper.objects.get(arxiv_id="2612.05429").card_status == "pending"
