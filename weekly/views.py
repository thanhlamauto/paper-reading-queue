from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q
from django.shortcuts import render

from ideas.models import Comment, Idea
from reading.models import QueueItem
from teams.service import member_team_or_404, use_team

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
            .select_related("uploaded_by", "idea").order_by("-updated_at"))
    reading = (QueueItem.objects.filter(user_id__in=member_ids, added_at__gte=start, added_at__lt=end)
               .select_related("paper", "user").order_by("-added_at"))

    return render(request, "weekly/this_week.html", {
        "week": week, "is_current": week == Week.current(),
        "members": members,
        "new_ideas": new_ideas, "moved_ideas": moved,
        "idea_talk": idea_talk.order_by("-last"), "paper_talk": paper_talk,
        "reading": reading, "runs": runs,
        "n_comments": talk.count(),
    })
