import logging

import httpx
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from llm.base import LLMError
from llm.factory import get_llm
from llm.retry import with_retry
from papers import pdf_text
from papers.localfile import local_path
from papers.models import Paper
from papers.sources import semantic_scholar
from reading.models import QueueItem

from .models import Question
from .prompts import ANSWER_PROMPT, ANSWER_SCHEMA, page_marked_text
from .tasks import enqueue_card

log = logging.getLogger(__name__)


def _context(request, paper, tab):
    item = None
    if request.user.is_authenticated:
        item = QueueItem.objects.filter(user=request.user, paper=paper).first()
    return {"paper": paper, "tab": tab, "item": item, "statuses": QueueItem.STATUS, "s": paper.summary or {}}


def _fallback_overview(s: dict) -> list[dict]:
    """Cards built before the overview existed still read as a short article."""
    parts = [("The problem", s.get("motivation")), ("What the paper does", s.get("summary")), ("What the results show", s.get("analysis"))]
    return [{"heading": h, "paragraphs": items} for h, items in parts if items]


def card(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    ctx = _context(request, paper, "card")
    ctx["overview"] = ctx["s"].get("overview") or _fallback_overview(ctx["s"])
    ctx["questions"] = Question.objects.filter(user=request.user, paper=paper) if request.user.is_authenticated else []
    return render(request, "cards/card.html", ctx)


def results(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    return render(request, "cards/results.html", _context(request, paper, "results"))


@login_required
@require_POST
def retry(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    if Paper.objects.filter(pk=paper.pk, card_status="failed").update(card_status="pending", card_error=""):
        enqueue_card(paper.pk)
    return redirect("cards:card", arxiv_id=arxiv_id)


@login_required
@require_POST
def ask(request, arxiv_id: str):
    """Answer a question from the paper's own text. Runs in the request: one model call, a few seconds."""
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    text = request.POST.get("question", "").strip()[:500]
    if not text:
        return render(request, "cards/_answer_error.html", {"message": "Type a question first."})
    if not paper.pdf_file:
        return render(request, "cards/_answer_error.html", {"message": "The paper's PDF is not downloaded yet. Wait for its card, then ask."})
    q = Question(user=request.user, paper=paper, text=text)
    try:
        with local_path(paper.pdf_file) as path:
            pages = pdf_text.extract(path)
    except pdf_text.NoTextLayer as exc:
        return render(request, "cards/_answer_error.html", {"message": str(exc)})
    earlier = Question.objects.filter(user=request.user, paper=paper).exclude(answer=[]).order_by("-created_at")[:3]
    history = "\n".join(f"Q: {e.text}\nA: {' '.join(p['text'] for p in e.answer)}" for e in reversed(earlier)) or "(none)"
    prompt = ANSWER_PROMPT.format(history=history, question=text)
    llm = get_llm()
    try:
        out = with_retry(lambda: llm.complete_json(prompt, ANSWER_SCHEMA, pdf_text=page_marked_text(pages)), schema=ANSWER_SCHEMA)
    except LLMError as exc:
        log.warning("Answer failed for %s: %s", arxiv_id, exc)
        q.error = "The model could not answer just now. Try again in a minute."
        q.save()
        return render(request, "cards/_qa.html", {"q": q, "paper": paper})
    n = len(pages)
    q.found_in_paper = bool(out.get("found_in_paper"))
    q.answer = [
        {"text": p["text"], "source_page": p.get("source_page") if isinstance(p.get("source_page"), int) and 1 <= p["source_page"] <= n else None}
        for p in out["answer"] if p.get("text")
    ]
    q.save()
    return render(request, "cards/_qa.html", {"q": q, "paper": paper})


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
    return render(request, "cards/_related.html", {"paper": paper, "refs": paper.related or [], "error": error, "queued": queued, "known": known})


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
