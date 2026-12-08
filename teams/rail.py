"""The right-hand column on the feed pages: where the team stands this week, at a glance."""

from datetime import timedelta

from django.db.models import Count
from django.utils import timezone


def team_rail(team, user) -> dict | None:
    if team is None:
        return None
    from daily.models import DailyItem
    from weekly.models import WeeklyUpdate
    from weekly.weeks import Week

    week = Week.current()
    start, end = week.bounds()
    published = set(WeeklyUpdate.objects.filter(team=team, week=str(week), status="published").values_list("author_id", flat=True))
    members = [(m.user, m.user_id in published) for m in team.memberships.select_related("user")]
    ideas = dict(team.ideas.values_list("status").annotate(n=Count("id")))
    hot = (DailyItem.objects.filter(team=team, feed_date__gte=timezone.localdate() - timedelta(days=7))
           .annotate(votes=Count("upvoted_by")).filter(votes__gt=0).select_related("paper").order_by("-votes", "-score")[:4])
    return {
        "week": week,
        "members": members,
        "n_updates": len(published),
        "n_runs": team.experiments.filter(updated_at__gte=start, updated_at__lt=end).count(),
        "ideas": {"new": ideas.get("new", 0), "testing": ideas.get("testing", 0), "has_results": ideas.get("has_results", 0)},
        "hot": hot,
        "mine_published": user.pk in published,
    }
