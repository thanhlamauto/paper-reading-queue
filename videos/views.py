from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from papers.models import Paper
from reading.models import QueueItem

from . import service
from .models import MODES, OFFERED_MODES, TERMINAL, Video, VideoJob

MODE_KEYS = {k: label for k, label in MODES if k in OFFERED_MODES}


def paper_videos(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    videos = {v.mode: v for v in Video.objects.filter(paper=paper)}
    jobs = {j.mode: j for j in VideoJob.objects.filter(paper=paper).order_by("created_at")}
    modes = [{"key": k, "label": label, "video": videos.get(k), "job": jobs.get(k)} for k, label in MODES if k in OFFERED_MODES]
    item = QueueItem.objects.filter(user=request.user, paper=paper).first() if request.user.is_authenticated else None
    from django.conf import settings

    from .models import AgentConnection

    byo = settings.VIDEO_BACKEND == "skill"
    agent = AgentConnection.objects.filter(user=request.user).order_by(F("last_seen_at").desc(nulls_last=True)).first() if byo and request.user.is_authenticated else None
    return render(request, "videos/paper.html", {"paper": paper, "modes": modes, "tab": "video", "item": item,
                                                 "statuses": QueueItem.STATUS, "byo": byo, "agent": agent})


@login_required
@require_POST
def request_video(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    mode = request.POST.get("mode", "high_level")
    if mode not in MODE_KEYS:
        return HttpResponseBadRequest("Unknown video mode")
    if paper.card_status != "ready":
        messages.warning(request, "The paper card must be ready before a video can be made.")
    else:
        service.request_video(request.user, paper, mode)
    return redirect("videos:paper", arxiv_id=arxiv_id)


@login_required
def job_status(request, pk: int):
    job = get_object_or_404(VideoJob.objects.select_related("paper"), pk=pk)
    return render(request, "videos/_job_status.html", {"job": job, "terminal": TERMINAL})


@login_required
@require_POST
def retry(request, pk: int):
    job = get_object_or_404(VideoJob, pk=pk, state="failed")
    service.retry(job)
    return redirect("videos:paper", arxiv_id=job.paper.arxiv_id)


@login_required
def connect_claude(request):
    """Bring your own Claude: make a key for the video agent that runs on the reader's own computer."""
    from django.conf import settings

    from agent.tools import TOOLS

    from .models import AgentConnection

    if request.method == "POST":
        if request.POST.get("action") == "disconnect":
            AgentConnection.objects.filter(user=request.user).delete()
            messages.success(request, "Your Claude is disconnected. Its keys no longer work.")
            return redirect("videos:connect")
        import secrets

        key = "lw_" + secrets.token_urlsafe(32)
        AgentConnection.objects.create(user=request.user, key_hash=AgentConnection.hash(key))
        # Older keys keep working, so a second setup (or a second click) never cuts off a Claude already connected.
        stale = AgentConnection.objects.filter(user=request.user).values_list("pk", flat=True)[AgentConnection.MAX_PER_USER:]
        AgentConnection.objects.filter(pk__in=list(stale)).delete()
        # Show the key once, after a redirect, so reloading the page can't make another.
        request.session["new_agent_key"] = key
        return redirect("videos:connect")
    new_key = request.session.pop("new_agent_key", "")
    conn = AgentConnection.objects.filter(user=request.user).order_by(F("last_seen_at").desc(nulls_last=True)).first()
    return render(request, "videos/connect.html", {
        "conn": conn, "new_key": new_key, "site": request.build_absolute_uri("/").rstrip("/"),
        "enabled": settings.VIDEO_BACKEND == "skill", "tools": TOOLS,
    })


def agent_script(request):
    """The video agent itself, so a reader can download it from the Connect Claude page."""
    from pathlib import Path

    from django.conf import settings
    from django.http import FileResponse

    return FileResponse(open(Path(settings.BASE_DIR) / "tools" / "video_agent.py", "rb"), as_attachment=True, filename="video_agent.py")
