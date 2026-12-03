from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from papers.models import Paper
from reading.models import QueueItem

from .tasks import enqueue_card


def _context(request, paper, tab):
    item = None
    if request.user.is_authenticated:
        item = QueueItem.objects.filter(user=request.user, paper=paper).first()
    return {"paper": paper, "tab": tab, "item": item, "statuses": QueueItem.STATUS, "s": paper.summary or {}}


def card(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    return render(request, "cards/card.html", _context(request, paper, "card"))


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
