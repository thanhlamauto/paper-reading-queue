from datetime import date

from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from cards.tasks import enqueue_card
from papers.models import Paper
from teams.service import member_team_or_404, use_team

from .models import DailyItem


def _team(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    return team


@login_required
def daily(request, slug):
    team = _team(request, slug)
    days = list(DailyItem.objects.filter(team=team).values_list("feed_date", flat=True).distinct().order_by("-feed_date")[:30])
    try:
        day = date.fromisoformat(request.GET.get("d", ""))
    except ValueError:
        day = days[0] if days else None
    items = []
    if day:
        items = sorted(DailyItem.objects.filter(team=team, feed_date=day).select_related("paper")
                       .annotate(votes=Count("upvoted_by")).prefetch_related("upvoted_by"),
                       key=lambda i: -(i.score + 1.5 * i.votes))
    mine = set(request.user.daily_upvotes.filter(team=team).values_list("pk", flat=True))
    for it in items:
        it.voted = it.pk in mine
    i = days.index(day) if day in days else -1
    from django.db.models import Count as _Count

    from ideas.models import Comment
    from teams.rail import team_rail

    talk = dict(Comment.objects.filter(team=team, paper__in=[it.paper for it in items]).values_list("paper_id").annotate(n=_Count("id")))
    for it in items:
        it.paper.n_comments = talk.get(it.paper_id, 0)
    return render(request, "daily/list.html", {
        "rail": team_rail(team, request.user),
        "items": items, "day": day, "older": days[i + 1] if 0 <= i < len(days) - 1 else None,
        "newer": days[i - 1] if i > 0 else None, "topics": team.topics,
    })


@login_required
@require_POST
def upvote(request, slug, pk):
    team = _team(request, slug)
    item = get_object_or_404(DailyItem, team=team, pk=pk)
    if item.upvoted_by.filter(pk=request.user.pk).exists():
        item.upvoted_by.remove(request.user)
    else:
        item.upvoted_by.add(request.user)
    ctx = {"item": item, "votes": item.upvoted_by.count(), "voted": item.upvoted_by.filter(pk=request.user.pk).exists()}
    if request.headers.get("HX-Request"):
        return render(request, "daily/_vote.html", ctx)
    back = request.META.get("HTTP_REFERER", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("daily:list", slug=team.slug)


@login_required
def open_paper(request, slug, arxiv_id):
    """Start the paper's card the first time someone opens it from the feed, then show the card."""
    _team(request, slug)
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id, daily_items__team__slug=slug)
    if Paper.objects.filter(pk=paper.pk, card_status__in=["none", "failed"]).update(card_status="pending"):
        enqueue_card(paper.pk)
    return redirect("cards:card", arxiv_id=arxiv_id)
