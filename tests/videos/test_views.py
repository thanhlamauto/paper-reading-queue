import pytest
from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.urls import reverse

from papers.models import Paper
from videos import service
from videos.models import Video, VideoJob
from videos.states import advance

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def no_worker(monkeypatch):
    monkeypatch.setattr(service, "_start", lambda job: None)


@pytest.fixture
def paper():
    return Paper.objects.create(arxiv_id="1706.03762", title="Attention", pdf_url="https://arxiv.org/pdf/1706.03762.pdf", card_status="ready")


@pytest.fixture
def lam_client(client):
    client.force_login(User.objects.create_user("lam", password="x"))
    return client


def test_request_defaults_to_overview(lam_client, paper):
    response = lam_client.post(reverse("videos:request", args=[paper.arxiv_id]))
    assert response.status_code == 302
    assert VideoJob.objects.get().mode == "high_level"


def test_request_high_level(lam_client, paper):
    lam_client.post(reverse("videos:request", args=[paper.arxiv_id]), {"mode": "high_level"})
    assert VideoJob.objects.get().mode == "high_level"


def test_request_rejects_unknown_mode(lam_client, paper):
    assert lam_client.post(reverse("videos:request", args=[paper.arxiv_id]), {"mode": "ultra"}).status_code == 400


def test_request_needs_ready_card(lam_client, paper):
    paper.card_status = "pending"
    paper.save()
    lam_client.post(reverse("videos:request", args=[paper.arxiv_id]))
    assert not VideoJob.objects.exists()


def test_status_partial_polls_while_running(lam_client, paper):
    job = VideoJob.objects.create(paper=paper)
    html = lam_client.get(reverse("videos:status", args=[job.pk])).content.decode()
    assert 'hx-trigger="every 3s"' in html


def test_status_partial_stops_polling_when_ready(lam_client, paper):
    job = VideoJob.objects.create(paper=paper, state="rendering")
    advance(job, "ready")
    Video.objects.create(paper=paper, mode="detailed", duration_s=10)
    html = lam_client.get(reverse("videos:status", args=[job.pk])).content.decode()
    assert "hx-trigger" not in html


def test_failed_status_shows_error_and_retry_button(lam_client, paper):
    job = VideoJob.objects.create(paper=paper, state="failed", error="Manim crashed")
    html = lam_client.get(reverse("videos:status", args=[job.pk])).content.decode()
    assert "Manim crashed" in html
    assert reverse("videos:retry", args=[job.pk]) in html
    lam_client.post(reverse("videos:retry", args=[job.pk]))
    job.refresh_from_db()
    assert job.state == "queued"


def test_admin_retry_action_requeues(paper, rf):
    job = VideoJob.objects.create(paper=paper, state="failed", error="x")
    model_admin = site._registry[VideoJob]
    request = rf.post("/")
    request.user = User.objects.create_superuser("admin", password="x")
    model_admin.message_user = lambda *a, **k: None
    model_admin.retry_jobs(request, VideoJob.objects.all())
    job.refresh_from_db()
    assert job.state == "queued"


def test_guest_cannot_request_video(client, paper):
    response = client.post(reverse("videos:request", args=[paper.arxiv_id]))
    assert response.status_code == 302
    assert "/accounts/login/" in response["Location"]
    assert not VideoJob.objects.exists()


def test_paper_page_shows_player_with_chapters(client, paper):
    Video.objects.create(paper=paper, mode="high_level", duration_s=60, mp4="videos/x.mp4", chapters=[{"title": "Multi-head attention", "start_s": 24.3}])
    html = client.get(reverse("videos:paper", args=[paper.arxiv_id])).content.decode()
    assert "<video" in html
    assert "Multi-head attention" in html
