"""The video agent's side door (actor: Video Agent).

With VIDEO_BACKEND=skill, videos are made outside the web app by Claude Code running the explainer-video
skill on the host (tools/video_agent.py). The agent claims the oldest queued job, gets the paper and its
card, reports that it is still alive while it works, and uploads the MP4, subtitles and chapters, or an error.
Every call needs the header "Authorization: Bearer <key>", the key the reader made on the Connect Claude page.
An agent only gets the jobs its own reader asked for.
"""
import json
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import AgentConnection, Video, VideoJob
from .states import IllegalTransition, advance


def _authorized(view):
    def wrapped(request, *args, **kwargs):
        given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if settings.VIDEO_BACKEND != "skill" or not given:
            raise Http404  # the door does not exist unless it is switched on
        conn = AgentConnection.objects.select_related("user").filter(key_hash=AgentConnection.hash(given)).first()
        if conn is None:
            return HttpResponse("Unknown key. Make a new one on the Connect Claude page.", status=401)
        AgentConnection.objects.filter(pk=conn.pk).update(last_seen_at=timezone.now())
        request.agent_user = conn.user
        return view(request, *args, **kwargs)
    return csrf_exempt(require_POST(wrapped))


def _own_job(request, pk: int, **extra) -> VideoJob:
    return get_object_or_404(VideoJob.objects.select_related("paper"), pk=pk, requested_by=request.agent_user, **extra)


def _card(paper) -> dict:
    s = paper.summary or {}
    return {
        "summary": [i["text"] for i in s.get("summary", [])],
        "motivation": [i["text"] for i in s.get("motivation", [])],
        "overview": s.get("overview", []),
        "components": [{"name": c.name, "description": c.description, "input_shape": c.input_shape,
                        "output_shape": c.output_shape, "page": c.source_page} for c in paper.components.all()],
        "results_tables": [{"caption": t.caption, "columns": t.columns, "rows": t.rows, "page": t.source_page}
                           for t in paper.result_tables.all()],
        "metrics": [{"name": m.name, "higher_is_better": m.higher_is_better, "explanation": m.explanation}
                    for m in paper.metrics.all()],
        "analysis": [i["text"] for i in s.get("analysis", [])],
    }


@_authorized
def claim(request):
    """Hand the oldest queued job to the agent, or 204 when there is none."""
    with transaction.atomic():
        job = (VideoJob.objects.select_for_update(skip_locked=True, of=("self",)).select_related("paper")
               .filter(state="queued", paper__card_status="ready", requested_by=request.agent_user)
               .order_by("created_at").first())
        if job is None:
            return HttpResponse(status=204)
        advance(job, "scripting")
    paper = job.paper
    return JsonResponse({
        "job": job.pk, "mode": job.mode, "arxiv_id": paper.arxiv_id, "title": paper.title, "authors": paper.authors,
        "abstract": paper.abstract,
        "pdf_url": request.build_absolute_uri(paper.pdf_file.url) if paper.pdf_file else paper.pdf_url,
        "card": _card(paper),
    })


@_authorized
def progress(request, pk: int):
    """The agent is still working: move the job along and keep it from being swept as stuck."""
    job = _own_job(request, pk)
    step = request.POST.get("state", "")
    try:
        if step and step != job.state:
            advance(job, step)
        else:
            VideoJob.objects.filter(pk=pk).update(updated_at=timezone.now())
    except IllegalTransition as exc:
        return HttpResponseBadRequest(str(exc))
    return JsonResponse({"state": VideoJob.objects.get(pk=pk).state})


@_authorized
def result(request, pk: int):
    job = _own_job(request, pk)
    if job.state in ("ready", "failed", "queued"):
        return HttpResponseBadRequest(f"This job is {job.state}")
    mp4 = request.FILES.get("mp4")
    if mp4 is None:
        return HttpResponseBadRequest("mp4 is required")
    try:
        chapters = json.loads(request.POST.get("chapters") or "[]")
        chapters = [{"title": str(c["title"])[:120], "start_s": float(c["start_s"])} for c in chapters]
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("chapters must be a JSON list of {title, start_s}")
    from .pipeline.compose import duration

    with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
        for chunk in mp4.chunks():
            tmp.write(chunk)
        tmp.flush()
        try:
            seconds = duration(Path(tmp.name))
        except Exception:  # noqa: BLE001 - whatever ffprobe fails on is not a playable video
            return HttpResponseBadRequest("The uploaded file is not a playable video")
        paper = job.paper
        # walk the job to ready whatever step the agent last reported
        order = ["scripting", "voicing", "rendering", "ready"]
        for state in order[order.index(job.state) + 1:] if job.state in order else []:
            advance(job, state)
        Video.objects.filter(paper=paper, mode=job.mode).delete()
        video = Video(paper=paper, mode=job.mode, duration_s=seconds, chapters=chapters)
        name = f"{paper.arxiv_id}-{job.mode}"
        tmp.seek(0)
        video.mp4.save(f"{name}.mp4", File(tmp), save=False)
        if request.FILES.get("srt"):
            video.subtitles.save(f"{name}.srt", request.FILES["srt"], save=False)
        video.save()
    return JsonResponse({"video": video.pk, "duration_s": seconds})


@_authorized
def fail(request, pk: int):
    job = _own_job(request, pk)
    if job.state not in ("failed", "ready", "queued"):
        advance(job, "failed", error=("Video agent: " + request.POST.get("error", "unknown error"))[:2000])
    return JsonResponse({"state": job.state})
