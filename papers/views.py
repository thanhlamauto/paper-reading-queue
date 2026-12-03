import httpx
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from reading.models import QueueItem
from reading.service import add_to_queue

from .models import Paper
from .ranking import rank_papers
from .sources import arxiv


def _profile_fields(user) -> set[str]:
    if user.is_authenticated and hasattr(user, "expertiseprofile"):
        return user.expertiseprofile.fields()
    return set()


def search(request):
    q = request.GET.get("q", "").strip()
    results, error = [], ""
    if q:
        try:
            results = rank_papers(arxiv.search(q, max_results=20), _profile_fields(request.user))
        except httpx.HTTPError:
            error = "arXiv could not be reached. Try again in a minute."
    queued = set()
    if request.user.is_authenticated:
        queued = set(QueueItem.objects.filter(user=request.user).values_list("paper__arxiv_id", flat=True))
    return render(request, "papers/search.html", {"q": q, "results": results, "error": error, "queued": queued})


@login_required
@require_POST
def import_paper(request):
    raw = request.POST.get("arxiv", "")
    arxiv_id = arxiv.normalize_id(raw)
    if not arxiv_id:
        return render(request, "papers/search.html", {"import_error": "Only arXiv links are supported", "import_value": raw}, status=400)
    try:
        meta = arxiv.fetch(arxiv_id)
    except (httpx.HTTPError, LookupError):
        return render(request, "papers/search.html", {"import_error": f"Could not find arXiv paper {arxiv_id}", "import_value": raw}, status=400)
    add_to_queue(request.user, meta)
    messages.success(request, f"Added “{meta.title}” to your queue. Its card is being built.")
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect("reading:list")


def explore(request):
    """Papers that already have a card, newest first, with a picture of their main figure."""
    papers = Paper.objects.filter(card_status="ready").order_by("-created_at")[:60]
    queued = set()
    if request.user.is_authenticated:
        queued = set(QueueItem.objects.filter(user=request.user).values_list("paper__arxiv_id", flat=True))
    return render(request, "papers/explore.html", {"papers": papers, "queued": queued})
