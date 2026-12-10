import httpx
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from reading.models import QueueItem
from reading.service import add_to_queue

from . import search_service
from .models import Paper
from .sources import arxiv


def _profile_fields(user) -> set[str]:
    if user.is_authenticated and hasattr(user, "expertiseprofile"):
        return user.expertiseprofile.fields()
    return set()


def search(request):
    q = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "relevance")
    since = request.GET.get("since", "")
    # The box is ticked by default; an unticked box sends nothing, so look for the form's own marker.
    ml_only = "ml" in request.GET or "sent" not in request.GET
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except ValueError:
        page = 1
    found, error = None, ""
    if q:
        found = search_service.search(q, sort=sort, since=since, ml_only=ml_only, page=page, fields=_profile_fields(request.user))
        if len(found.failed) == 3:
            error = "None of the search engines could be reached. Try again in a minute."
    queued = set()
    if request.user.is_authenticated:
        queued = set(QueueItem.objects.filter(user=request.user).values_list("paper__arxiv_id", flat=True))
    results = found.papers if found else []
    ready = set(Paper.objects.filter(arxiv_id__in=[m.arxiv_id for m in results], card_status="ready").values_list("arxiv_id", flat=True))
    params = request.GET.copy()
    params["page"] = page + 1
    return render(request, "papers/search.html", {
        "q": q, "results": results, "error": error, "queued": queued, "ready": ready,
        "failed": found.failed if found and not error else [],
        "sort": sort, "since": since, "ml_only": ml_only, "page": page, "next_query": params.urlencode(),
        "sorts": [("relevance", "Most relevant"), ("newest", "Newest first"), ("cited", "Most cited")],
        "periods": [("", "Any time"), ("week", "Past week"), ("month", "Past month"), ("year", "Past year"), ("3years", "Past 3 years")],
    })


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


EXPLORE_VIEWS = [("trending", "Trending"), ("summarized", "Summarized")]


def explore(request):
    """Trending: what ML researchers are reading now (Hugging Face daily papers and alphaXiv). Summarized: papers
    that already have our card, newest first."""
    from django.db.models import Q

    from teams.rail import team_rail
    from teams.service import current_team

    view = request.GET.get("view", "trending")
    if view not in dict(EXPLORE_VIEWS):
        view = "trending"
    if view == "trending":
        papers = Paper.objects.filter(trending__isnull=False).select_related("trending").order_by(
            "-trending__last_seen", "trending__rank", "-trending__upvotes")
    else:
        papers = Paper.objects.filter(card_status="ready").select_related("trending").order_by("-created_at")
    topic = request.GET.get("topic", "").strip()
    team = current_team(request)
    if topic:
        papers = papers.filter(Q(title__icontains=topic) | Q(abstract__icontains=topic))
    papers = list(papers[:60])
    queued, talk = set(), {}
    if request.user.is_authenticated:
        queued = set(QueueItem.objects.filter(user=request.user).values_list("paper__arxiv_id", flat=True))
    if team:
        from django.db.models import Count

        from ideas.models import Comment

        talk = dict(Comment.objects.filter(team=team, paper__in=papers).values_list("paper_id").annotate(n=Count("id")))
    for p in papers:
        p.n_comments = talk.get(p.pk, 0)
        p.trend = getattr(p, "trending", None)
    return render(request, "papers/explore.html", {
        "papers": papers, "queued": queued, "topic": topic, "topics": (team.topics if team else []) or [],
        "view": view, "views": EXPLORE_VIEWS,
        "rail": team_rail(team, request.user) if request.user.is_authenticated else None,
    })
