from django.contrib import messages
from django.contrib.auth.decorators import login_required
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
    return render(request, "videos/paper.html", {"paper": paper, "modes": modes, "tab": "video", "item": item, "statuses": QueueItem.STATUS})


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
