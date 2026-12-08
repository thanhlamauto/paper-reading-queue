from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q
from django.shortcuts import redirect, render
from django.urls import reverse

from experiments.charts import line_chart
from ideas.models import Comment, Idea
from reading.models import QueueItem
from teams.service import member_team_or_404, use_team

from . import drafting
from .models import SECTIONS, WeeklyUpdate
from .weeks import Week


@login_required
def this_week(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    week = Week.parse(request.GET.get("w", "")) or Week.current()
    start, end = week.bounds()
    in_week = {"created_at__gte": start, "created_at__lt": end}

    members = team.memberships.select_related("user")
    member_ids = [m.user_id for m in members]

    new_ideas = Idea.objects.filter(team=team, **in_week).select_related("author")
    moved = (Idea.objects.filter(team=team, status_changed_at__gte=start, status_changed_at__lt=end)
             .exclude(pk__in=new_ideas.values("pk")).select_related("author"))
    # discussions active this week: one row per idea or paper, newest activity first
    talk = Comment.objects.filter(team=team, **in_week)
    idea_talk = (Idea.objects.filter(team=team, comments__in=talk).annotate(n=Count("comments", filter=Q(comments__in=talk)),
                 last=Max("comments__created_at")))
    paper_talk = (talk.filter(paper__isnull=False).values("paper__arxiv_id", "paper__title")
                  .annotate(n=Count("id"), last=Max("created_at")).order_by("-last"))
    runs = (team.experiments.filter(updated_at__gte=start, updated_at__lt=end)
            .select_related("uploaded_by", "idea__team").order_by("-updated_at"))
    reading = (QueueItem.objects.filter(user_id__in=member_ids, added_at__gte=start, added_at__lt=end)
               .select_related("paper", "user").order_by("-added_at"))

    updates = list(WeeklyUpdate.objects.filter(team=team, week=str(week), status="published").select_related("author"))
    return render(request, "weekly/this_week.html", {
        "week": week, "is_current": week == Week.current(),
        "members": members,
        "new_ideas": new_ideas, "moved_ideas": moved,
        "idea_talk": idea_talk.order_by("-last"), "paper_talk": paper_talk,
        "reading": reading, "runs": runs,
        "n_comments": talk.count(),
        "updates": updates, "published_ids": {u.author_id for u in updates},
        "mine": WeeklyUpdate.objects.filter(team=team, week=str(week), author=request.user).first(),
    })


def _week(request) -> Week:
    return Week.parse(request.GET.get("w", "") or request.POST.get("w", "")) or Week.current()



@login_required
def update_edit(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    week = _week(request)
    upd = WeeklyUpdate.objects.filter(team=team, author=request.user, week=str(week)).first() or \
        WeeklyUpdate(team=team, author=request.user, week=str(week))
    error = ""
    if request.method == "POST":
        for key, _ in SECTIONS:
            setattr(upd, key, request.POST.get(key, "")[:5000])
        action = request.POST.get("action", "save")
        upd.save()
        try:
            if action == "publish":
                upd.publish()
            elif action == "unpublish":
                upd.unpublish()
        except ValueError as exc:
            error = str(exc)
        if not error:
            if action == "draft":
                filled = drafting.draft(upd)
                messages.info(request, "Filled " + ", ".join(dict(SECTIONS)[k].lower() for k in filled) + ". Check it before you publish."
                              if filled else "Nothing to draft from: no runs, ideas or comments of yours this week.")
                return redirect(reverse("weekly:update", args=[team.slug]) + f"?w={week}")
            if action == "publish":
                messages.success(request, "Published. Your team can see it now.")
            return redirect(reverse("weekly:week", args=[team.slug]) + f"?w={week}")
    return render(request, "weekly/update_form.html", {"upd": upd, "week": week, "sections": SECTIONS, "error": error,
                                                         "is_current": week == Week.current()})


@login_required
def slides(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    week = _week(request)
    start, end = week.bounds()
    updates = list(WeeklyUpdate.objects.filter(team=team, week=str(week), status="published")
                   .select_related("author").prefetch_related("experiments").order_by("author__first_name", "author__email"))
    runs = list(team.experiments.filter(updated_at__gte=start, updated_at__lt=end).select_related("uploaded_by", "idea__team"))
    run_slides = []
    for e in runs[:12]:
        name, pts = next(iter(sorted(e.curves.items())), (None, None))
        run_slides.append({"e": e, "chart_name": name, "chart": line_chart([(e.name, pts)]) if pts else None})
    from ideas.models import IDEA_STATUS

    ideas = list(Idea.objects.filter(team=team).exclude(status="dropped").order_by("-updated_at"))
    board = [(label, [i for i in ideas if i.status == s][:8]) for s, label in IDEA_STATUS if s != "dropped"]
    open_q = [u for u in updates if u.blockers.strip()]
    return render(request, "weekly/slides.html", {
        "week": week, "updates": updates, "run_slides": run_slides, "board": board if ideas else None, "open_q": open_q,
        "missing": [m for m in team.memberships.select_related("user") if m.user_id not in {u.author_id for u in updates}],
    })
