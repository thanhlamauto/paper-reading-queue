"""The team's daily papers: new arXiv papers on the team's topics, plus what is trending, each with the
reason it was picked. Members upvote what the team should read."""

from django.conf import settings
from django.db import models

from papers.models import Paper
from teams.models import Team


class DailyItem(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="daily_items")
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="daily_items")
    feed_date = models.DateField(help_text="The day it first appeared in this team's feed")
    score = models.FloatField(default=0)
    # e.g. ["Matches topic: video diffusion", "Trending on Hugging Face (#3)"]
    reasons = models.JSONField(default=list, blank=True)
    upvoted_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="daily_upvotes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-feed_date", "-score"]
        constraints = [models.UniqueConstraint(fields=["team", "paper"], name="one_daily_item_per_team_paper")]

    def __str__(self) -> str:
        return f"{self.team} {self.feed_date} {self.paper.arxiv_id}"
