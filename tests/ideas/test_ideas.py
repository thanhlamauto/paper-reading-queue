from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from ideas.models import Comment, Idea
from papers.models import Paper
from teams.models import Membership
from teams.service import create_team
from weekly.weeks import Week

pytestmark = pytest.mark.django_db


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", email="lam@example.com")
    client.force_login(u)
    return u


@pytest.fixture
def team(lam):
    return create_team(lam, "Vision Lab")


@pytest.fixture
def paper():
    return Paper.objects.create(arxiv_id="1706.03762", title="Attention Is All You Need", pdf_url="https://arxiv.org/pdf/1706.03762")


def test_create_idea_links_known_papers(client, team, paper):
    r = client.post(reverse("ideas:new", args=[team.slug]),
                    {"title": "Sparse attention for long video", "hypothesis": "Halve memory, same accuracy.",
                     "papers": "https://arxiv.org/abs/1706.03762v7"})
    idea = Idea.objects.get()
    assert r["Location"] == idea.get_absolute_url()
    assert list(idea.papers.all()) == [paper]
    assert idea.status == "new" and idea.team == team


def test_unknown_paper_is_reported_not_fatal(client, team, monkeypatch):
    from papers.sources import arxiv

    def boom(_):
        raise LookupError("not on arXiv")

    monkeypatch.setattr(arxiv, "fetch", boom)
    client.post(reverse("ideas:new", args=[team.slug]), {"title": "x", "hypothesis": "y", "papers": "9999.99999"})
    idea = Idea.objects.get()
    assert idea.papers.count() == 0
    assert b"Could not find on arXiv: 9999.99999" in client.get(idea.get_absolute_url()).content


def test_status_follows_the_allowed_moves(client, team, lam):
    idea = Idea.objects.create(team=team, author=lam, title="t", hypothesis="h")
    url = reverse("ideas:status", args=[team.slug, idea.pk])
    assert client.post(url, {"status": "has_results"}).status_code == 400
    client.post(url, {"status": "testing"})
    client.post(url, {"status": "has_results"})
    idea.refresh_from_db()
    assert idea.status == "has_results"


def test_other_teams_cannot_see_or_comment(client, lam):
    other = User.objects.create_user("o", email="o@example.com")
    their = create_team(other, "Other")
    idea = Idea.objects.create(team=their, author=other, title="secret", hypothesis="h")
    assert client.get(idea.get_absolute_url()).status_code == 404
    assert client.post(reverse("ideas:comment", args=[their.slug, idea.pk]), {"body": "hi"}).status_code == 404
    assert not Comment.objects.exists()


def test_comment_and_reply_on_an_idea(client, team, lam):
    idea = Idea.objects.create(team=team, author=lam, title="t", hypothesis="h")
    url = reverse("ideas:comment", args=[team.slug, idea.pk])
    r = client.post(url, {"body": "Which dataset?"}, HTTP_HX_REQUEST="true")
    assert b"Which dataset?" in r.content
    top = Comment.objects.get()
    client.post(url, {"body": "Kinetics", "parent": top.pk}, HTTP_HX_REQUEST="true")
    assert top.replies.get().body == "Kinetics"


def test_reply_must_stay_in_its_discussion(client, team, lam, paper):
    a = Idea.objects.create(team=team, author=lam, title="a", hypothesis="h")
    b = Idea.objects.create(team=team, author=lam, title="b", hypothesis="h")
    c = Comment.objects.create(team=team, author=lam, idea=a, body="on a")
    r = client.post(reverse("ideas:comment", args=[team.slug, b.pk]), {"body": "x", "parent": c.pk})
    assert r.status_code == 400


def test_passage_comment_on_a_paper(client, team, paper):
    r = client.post(reverse("ideas:paper_comment", args=[team.slug, paper.arxiv_id]),
                    {"body": "Is this scaling still true?", "quote": "We scale the dot products by 1/sqrt(d_k)", "page": 4},
                    HTTP_HX_REQUEST="true")
    c = Comment.objects.get()
    assert (c.paper, c.page, c.quote) == (paper, 4, "We scale the dot products by 1/sqrt(d_k)")
    assert b"p. 4" in r.content
    thread = client.get(reverse("ideas:paper_thread", args=[team.slug, paper.arxiv_id]))
    assert b"Is this scaling still true?" in thread.content


def test_this_week_shows_the_weeks_activity_only(client, team, lam, paper):
    Membership.objects.create(team=team, user=User.objects.create_user("minh", email="minh@example.com"))
    new = Idea.objects.create(team=team, author=lam, title="Fresh idea", hypothesis="h")
    old = Idea.objects.create(team=team, author=lam, title="Old idea", hypothesis="h")
    Idea.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=30),
                                          status_changed_at=timezone.now() - timedelta(days=30))
    Comment.objects.create(team=team, author=lam, paper=paper, body="hm")
    page = client.get(reverse("weekly:week", args=[team.slug])).content.decode()
    assert "Fresh idea" in page and "Old idea" not in page
    assert "Attention Is All You Need" in page
    assert "minh@example.com" in page
    last = client.get(reverse("weekly:week", args=[team.slug]) + f"?w={Week.current().prev()}").content.decode()
    assert "Fresh idea" not in last
    assert new.get_absolute_url() not in last


def test_week_helpers():
    w = Week.parse("2026-W50")
    assert str(w) == "2026-W50" and w.monday.isoformat() == "2026-12-07"
    assert str(w.prev()) == "2026-W49" and str(w.next()) == "2026-W51"
    assert Week.parse("junk") is None and Week.parse("2026-W60") is None
