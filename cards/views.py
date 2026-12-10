import logging
from datetime import timedelta

import httpx
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from papers.models import Paper
from papers.sources import semantic_scholar
from reading.models import QueueItem

from .answer import RETRY_LATER
from .models import Question
from .tasks import enqueue_answer, enqueue_card

# A question still pending after this long lost its worker; the page shows it as failed.
ANSWER_TIMEOUT = timedelta(minutes=5)
CARD_STALE = timedelta(minutes=15)  # a build still "pending" after this is treated as lost and can be restarted


def card_stuck(paper: Paper) -> bool:
    return paper.card_status == "pending" and (
        paper.card_started_at is None or paper.card_started_at < timezone.now() - CARD_STALE)


def ensure_pdf(paper: Paper) -> bool:
    """Download the paper's PDF from arXiv once. False if arXiv can't be reached."""
    if paper.pdf_file:
        return True
    from django.core.files.base import ContentFile

    from papers.sources import arxiv

    try:
        data = arxiv.download_pdf(paper.pdf_url)
    except httpx.HTTPError as exc:
        log.warning("pdf download failed for %s: %s", paper.arxiv_id, exc)
        return False
    if not data.startswith(b"%PDF"):
        return False
    paper.pdf_file.save(f"{paper.arxiv_id}.pdf", ContentFile(data), save=False)
    Paper.objects.filter(pk=paper.pk).update(pdf_file=paper.pdf_file.name)
    return True

log = logging.getLogger(__name__)


def _context(request, paper, tab):
    item = None
    if request.user.is_authenticated:
        item = QueueItem.objects.filter(user=request.user, paper=paper).first()
    return {"paper": paper, "tab": tab, "item": item, "statuses": QueueItem.STATUS, "s": paper.summary or {},
            "trend": getattr(paper, "trending", None), "stuck": card_stuck(paper), "ask_limit": settings.ASK_DAILY_LIMIT}


def _fallback_overview(s: dict) -> list[dict]:
    """Cards built before the overview existed still read as a short article."""
    parts = [("The problem", s.get("motivation")), ("What the paper does", s.get("summary")), ("What the results show", s.get("analysis"))]
    return [{"heading": h, "paragraphs": items} for h, items in parts if items]


def bibtex(paper: Paper) -> str:
    import re

    last = (paper.authors[0].split()[-1] if paper.authors else "anon").lower()
    year = paper.published.year if paper.published else ""
    first = next((w.lower() for w in re.findall(r"[A-Za-z]+", paper.title) if len(w) > 3), "paper")
    key = re.sub(r"[^a-z0-9]", "", f"{last}{year}{first}")
    lines = [f"@misc{{{key},", f"  title={{{paper.title}}},", f"  author={{{' and '.join(paper.authors) or 'Unknown'}}},"]
    if year:
        lines.append(f"  year={{{year}}},")
    lines += [f"  eprint={{{paper.arxiv_id}}},", "  archivePrefix={arXiv},"]
    if paper.categories:
        lines.append(f"  primaryClass={{{paper.categories[0]}}},")
    lines += [f"  url={{https://arxiv.org/abs/{paper.arxiv_id}}}", "}"]
    return "\n".join(lines)


def _page(request, paper: Paper, tab: str) -> dict:
    """What both views of a paper show: header actions, saved state, team talk, chat history."""
    from teams.service import current_team

    ctx = _context(request, paper, tab)
    ctx["queued"] = ctx["item"] is not None
    ctx["n_comments"] = 0
    team = current_team(request) if request.user.is_authenticated else None
    if team:
        from ideas.models import Comment

        ctx["n_comments"] = Comment.objects.filter(team=team, paper=paper).count()
    ctx["questions"] = Question.objects.filter(user=request.user, paper=paper) if request.user.is_authenticated else []
    if request.user.is_authenticated:
        from videos.models import AgentConnection

        ctx["agent_connected"] = AgentConnection.objects.filter(user=request.user).exists()
    return ctx


def card(request, arxiv_id: str):
    """Abstract view: what the paper is, our overview of it, and its details."""
    paper = get_object_or_404(Paper.objects.select_related("trending"), arxiv_id=arxiv_id)
    ctx = _page(request, paper, "card")
    ctx["overview"] = ctx["s"].get("overview") or _fallback_overview(ctx["s"])
    ctx["bibtex"] = bibtex(paper)
    return render(request, "cards/card.html", ctx)


def read(request, arxiv_id: str):
    """Paper view: the PDF in the site's own reader, with the assistant beside it."""
    paper = get_object_or_404(Paper.objects.select_related("trending"), arxiv_id=arxiv_id)
    return render(request, "cards/read.html", _page(request, paper, "read"))


def pdf(request, arxiv_id: str):
    """The paper's PDF from this site, so the reader can load it, fetched from arXiv the first time."""
    from django.http import FileResponse

    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    if not ensure_pdf(paper):
        return redirect(paper.pdf_url)
    download = "download" in request.GET
    resp = FileResponse(paper.pdf_file.open("rb"), content_type="application/pdf", as_attachment=download,
                        filename=f"{paper.arxiv_id}.pdf")
    resp["Cache-Control"] = "private, max-age=86400"
    return resp


def card_status(request, arxiv_id: str):
    """Polled while a card builds: reloads the page once it is ready or has failed."""
    from django.http import HttpResponse

    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    if paper.card_status in ("ready", "failed") or card_stuck(paper):
        return HttpResponse(status=200, headers={"HX-Refresh": "true"})
    return HttpResponse(status=204)


def results(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    return render(request, "cards/results.html", _context(request, paper, "results"))


@login_required
@require_POST
def retry(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    # "none": a trending paper nobody has summarized yet; a "pending" one that is stuck is restarted
    restartable = ["failed", "none"] + (["pending"] if card_stuck(paper) else [])
    if Paper.objects.filter(pk=paper.pk, card_status__in=restartable).update(card_status="pending", card_error=""):
        enqueue_card(paper.pk)
    return redirect("cards:card", arxiv_id=arxiv_id)


@login_required
@require_POST
def ask(request, arxiv_id: str):
    """Take a question; the worker answers it from the paper's text and the page polls for the answer."""
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    text = request.POST.get("question", "").strip()[:500]
    if not text:
        return render(request, "cards/_answer_error.html", {"message": "Type a question first."})
    if not ensure_pdf(paper):
        return render(request, "cards/_answer_error.html", {"message": "arXiv could not be reached to read the paper. Try again in a minute."})
    limit = settings.ASK_DAILY_LIMIT
    asked = Question.objects.filter(user=request.user, created_at__gte=timezone.now() - timedelta(days=1)).count()
    if asked >= limit:
        return render(request, "cards/_answer_error.html", {
            "message": f"You have asked {limit} questions in the last 24 hours, the daily limit. Ask again tomorrow."})
    q = Question.objects.create(user=request.user, paper=paper, text=text, status="pending")
    enqueue_answer(q.pk)
    q.refresh_from_db()
    return render(request, "cards/_qa.html", {"q": q, "paper": paper})


@login_required
def question(request, arxiv_id: str, pk: int):
    """One question's current state, polled by the page while the worker answers it."""
    q = get_object_or_404(Question, pk=pk, user=request.user, paper__arxiv_id=arxiv_id)
    if q.status in Question.OPEN and q.created_at < timezone.now() - ANSWER_TIMEOUT:
        q.status, q.error = "failed", RETRY_LATER
        q.save(update_fields=["status", "error"])
    return render(request, "cards/_qa.html", {"q": q, "paper": q.paper})


def related(request, arxiv_id: str):
    """Papers this one builds on. Fetched once from Semantic Scholar, then kept."""
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    error = ""
    if paper.related is None:
        try:
            paper.related = semantic_scholar.references(paper.arxiv_id)
            paper.save(update_fields=["related"])
        except (httpx.HTTPError, ValueError):
            error = "Semantic Scholar could not be reached, so related papers are not shown."
    queued, known = set(), set()
    ids = [r["arxiv_id"] for r in paper.related or []]
    if request.user.is_authenticated:
        queued = set(QueueItem.objects.filter(user=request.user, paper__arxiv_id__in=ids).values_list("paper__arxiv_id", flat=True))
    known = set(Paper.objects.filter(arxiv_id__in=ids, card_status="ready").values_list("arxiv_id", flat=True))
    template = "cards/_related_compact.html" if request.GET.get("compact") else "cards/_related.html"
    return render(request, template, {"paper": paper, "refs": paper.related or [], "error": error, "queued": queued, "known": known})


def slides(request, arxiv_id: str):
    """A short deck for presenting the paper at the team meeting, built from its card: no extra model call."""
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    if paper.card_status != "ready":
        return redirect("cards:card", arxiv_id=arxiv_id)
    s = paper.summary or {}
    sections = s.get("overview") or _fallback_overview(s)
    asks = []
    from teams.service import current_team

    team = current_team(request) if request.user.is_authenticated else None
    if team:
        from ideas.models import Comment

        asks = list(Comment.objects.filter(team=team, paper=paper, parent__isnull=True).select_related("author")
                    .order_by("-created_at")[:6])
    return render(request, "cards/slides.html", {
        "paper": paper, "sections": sections[:6], "table": paper.result_tables.first(),
        "analysis": s.get("analysis") or [], "asks": asks,
    })
