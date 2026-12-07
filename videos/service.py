from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django_q.tasks import async_task

from papers.models import Paper

from .models import TERMINAL, Video, VideoJob
from .states import advance


def _start(job: VideoJob) -> None:
    if settings.VIDEO_BACKEND == "skill":
        return  # the video agent on the host picks queued jobs up itself (videos/agent_api.py)
    transaction.on_commit(lambda: async_task("videos.tasks.run_video_job", job.pk, task_name=f"video-{job.pk}"))


def request_video(user, paper: Paper, mode: str = "high_level") -> Video | VideoJob:
    """Return the finished video, or the job making it. Readers share both."""
    video = Video.objects.filter(paper=paper, mode=mode).first()
    if video:
        return video
    try:
        with transaction.atomic():
            job = VideoJob.objects.create(paper=paper, mode=mode)
        created = True
    except IntegrityError:  # someone else started the same job a moment ago
        job = VideoJob.objects.exclude(state__in=TERMINAL).get(paper=paper, mode=mode)
        created = False
    job.requested_by.add(user)
    if created:
        _start(job)
    return job


def retry(job: VideoJob) -> VideoJob:
    advance(job, "queued")
    job.attempts += 1
    job.save(update_fields=["attempts"])
    _start(job)
    return job


def sweep_stale(minutes: int | None = None) -> int:
    """Jobs whose worker died stay stuck; mark them failed so they can be retried."""
    minutes = minutes or settings.VIDEO_STALE_MINUTES
    cutoff = timezone.now() - timedelta(minutes=minutes)
    return (
        VideoJob.objects.exclude(state__in=TERMINAL)
        .exclude(state="queued")
        .filter(updated_at__lt=cutoff)
        .update(state="failed", error="Worker stopped responding", updated_at=timezone.now())
    )
