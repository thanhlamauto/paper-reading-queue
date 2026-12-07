from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils import timezone

from papers.models import Paper
from videos import service
from videos.models import Video, VideoJob
from videos.states import IllegalTransition, advance

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def no_worker(monkeypatch):
    started = []
    monkeypatch.setattr(service, "_start", lambda job: started.append(job.pk))
    return started


@pytest.fixture
def paper():
    return Paper.objects.create(arxiv_id="1706.03762", title="Attention", pdf_url="https://arxiv.org/pdf/1706.03762.pdf")


@pytest.fixture
def lam():
    return User.objects.create_user("lam", password="x")


def test_happy_path_transitions(paper):
    job = VideoJob.objects.create(paper=paper, mode="detailed")
    for state in ["scripting", "voicing", "rendering", "ready"]:
        advance(job, state)
    assert job.state == "ready"


def test_illegal_transition_raises(paper):
    job = VideoJob.objects.create(paper=paper)
    with pytest.raises(IllegalTransition):
        advance(job, "ready")


def test_failure_records_error(paper):
    job = VideoJob.objects.create(paper=paper)
    advance(job, "scripting")
    advance(job, "failed", error="boom")
    job.refresh_from_db()
    assert (job.state, job.error) == ("failed", "boom")


def test_default_mode_is_the_overview(paper, lam, no_worker):
    job = service.request_video(lam, paper)
    assert isinstance(job, VideoJob)
    assert job.mode == "high_level"
    assert no_worker == [job.pk]


def test_request_returns_existing_video(paper, lam, no_worker):
    video = Video.objects.create(paper=paper, mode="detailed", duration_s=60)
    assert service.request_video(lam, paper, "detailed") == video
    assert no_worker == []


def test_concurrent_requests_create_one_job(paper, lam, no_worker):
    an = User.objects.create_user("an", password="x")
    a = service.request_video(lam, paper, "detailed")
    b = service.request_video(an, paper, "detailed")
    assert a.pk == b.pk
    assert set(a.requested_by.values_list("username", flat=True)) == {"lam", "an"}
    assert len(no_worker) == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        VideoJob.objects.create(paper=paper, mode="detailed")


def test_modes_get_separate_jobs(paper, lam):
    a = service.request_video(lam, paper, "detailed")
    b = service.request_video(lam, paper, "high_level")
    assert a.pk != b.pk


def test_retry_requeues_failed_job(paper, lam, no_worker):
    job = service.request_video(lam, paper)
    advance(job, "scripting")
    advance(job, "failed", error="x")
    service.retry(job)
    job.refresh_from_db()
    assert (job.state, job.attempts, job.error) == ("queued", 1, "")
    assert no_worker == [job.pk, job.pk]


def test_failed_job_does_not_block_new_request(paper, lam):
    job = service.request_video(lam, paper)
    advance(job, "scripting")
    advance(job, "failed", error="x")
    new = service.request_video(lam, paper)
    assert new.pk != job.pk


def test_sweep_fails_stale_rendering_job(paper):
    job = VideoJob.objects.create(paper=paper, state="rendering")
    VideoJob.objects.filter(pk=job.pk).update(updated_at=timezone.now() - timedelta(minutes=31))
    fresh = VideoJob.objects.create(paper=paper, mode="detailed", state="voicing")
    assert service.sweep_stale(30) == 1
    job.refresh_from_db()
    fresh.refresh_from_db()
    assert (job.state, job.error) == ("failed", "Worker stopped responding")
    assert fresh.state == "voicing"
