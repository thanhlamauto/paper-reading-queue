from datetime import date

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from daily import service, trending
from daily.models import DailyItem
from papers.models import Paper, PaperMeta
from teams.service import create_team

pytestmark = pytest.mark.django_db


def meta(aid, title, abstract="", published=None):
    return PaperMeta(arxiv_id=aid, title=title, authors=["A. Author"], abstract=abstract,
                     pdf_url=f"https://arxiv.org/pdf/{aid}", published=published or date.today())


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", email="lam@example.com")
    client.force_login(u)
    return u


@pytest.fixture
def team(lam):
    t = create_team(lam, "Vision Lab")
    t.topics = ["video diffusion", "sparse attention"]
    t.save()
    return t


def test_trending_ids_from_scraped_markdown():
    md = ("[Paper one](https://huggingface.co/papers/2512.01234) and [two](/papers/2512.04321)\n"
          "see https://arxiv.org/abs/2512.01234v2 again, [three](https://www.alphaxiv.org/abs/2511.00001)")
    assert trending.ids_in(md) == ["2512.01234", "2512.04321", "2511.00001"]


def test_trending_never_raises(settings, monkeypatch):
    import httpx

    settings.FIRECRAWL_ENABLED = True

    def boom(url):
        raise httpx.ConnectError("blocked")

    monkeypatch.setattr(trending, "scrape", boom)
    assert trending.trending() == {}


def test_run_scores_topics_and_trending_and_skips_repeats(team, monkeypatch, settings):
    settings.FIRECRAWL_ENABLED = False
    by_topic = {
        "video diffusion": [meta("2512.00001", "Fast video diffusion with sparse attention", "We study video diffusion."),
                            meta("2512.00002", "A survey of diffusion", "Images only.")],
        "sparse attention": [],
    }
    monkeypatch.setattr(service.arxiv, "search", lambda q, **k: by_topic[q])
    monkeypatch.setattr(service.trending_mod, "trending", lambda: {"2512.00009": ("Hugging Face daily papers", 1)})
    monkeypatch.setattr(service, "fetch_many", lambda ids: [meta("2512.00009", "Unrelated trending paper")])
    assert service.run(pause=0) == {team.slug: 2}
    items = {i.paper.arxiv_id: i for i in DailyItem.objects.all()}
    assert set(items) == {"2512.00001", "2512.00009"}  # 00002 matches no topic word-for-word
    assert items["2512.00001"].reasons == ["Matches topic: video diffusion", "Matches topic: sparse attention"]
    assert items["2512.00009"].reasons == ["Trending on Hugging Face daily papers (#1)"]
    assert items["2512.00001"].score > items["2512.00009"].score
    assert service.run(pause=0) == {team.slug: 0}


def test_page_upvote_and_open(client, team, lam, monkeypatch):
    p = Paper.objects.create(arxiv_id="2512.00001", title="Fast video diffusion", pdf_url="https://arxiv.org/pdf/2512.00001")
    item = DailyItem.objects.create(team=team, paper=p, feed_date=date.today(), score=4, reasons=["Matches topic: video diffusion"])
    page = client.get(reverse("daily:list", args=[team.slug])).content.decode()
    assert "Fast video diffusion" in page and "Matches topic: video diffusion" in page
    r = client.post(reverse("daily:upvote", args=[team.slug, item.pk]), HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and 'aria-pressed="true"' in r.content.decode() and item.upvoted_by.count() == 1
    client.post(reverse("daily:upvote", args=[team.slug, item.pk]), HTTP_HX_REQUEST="true")
    assert item.upvoted_by.count() == 0
    started = []
    monkeypatch.setattr("daily.views.enqueue_card", started.append)
    r = client.get(reverse("daily:open", args=[team.slug, p.arxiv_id]))
    assert r["Location"] == reverse("cards:card", args=[p.arxiv_id]) and started == [p.pk]
    client.force_login(User.objects.create_user("stranger"))
    assert client.get(reverse("daily:list", args=[team.slug])).status_code == 404


def test_paper_slides_from_the_card(client, team):
    p = Paper.objects.create(arxiv_id="1706.03762", title="Attention Is All You Need", pdf_url="https://arxiv.org/pdf/1706.03762",
                             card_status="ready", summary={
                                 "overview": [{"heading": "The problem", "paragraphs": [{"text": "RNNs are slow.", "source_page": 1}]}],
                                 "analysis": [{"text": "No error bars.", "source_page": 8}]})
    page = client.get(reverse("cards:slides", args=[p.arxiv_id])).content.decode()
    assert "RNNs are slow." in page and "No error bars." in page and page.count('class="slide') == 4
    p.card_status = "pending"
    p.save()
    assert client.get(reverse("cards:slides", args=[p.arxiv_id])).status_code == 302
