"""Ideas a team is weighing, and the discussion around ideas, papers and experiments."""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from papers.models import Paper
from teams.models import Team, WithTeam

# new -> testing -> has_results; any of them -> dropped (and back to new to revive it)
IDEA_STATUS = [
    ("new", "New"),
    ("testing", "Testing"),
    ("has_results", "Has results"),
    ("dropped", "Dropped"),
]
NEXT_STATUS = {
    "new": ["testing", "dropped"],
    "testing": ["has_results", "dropped"],
    "has_results": ["testing", "dropped"],
    "dropped": ["new"],
}


class Idea(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="ideas")
    objects = WithTeam()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="ideas")
    title = models.CharField(max_length=200)
    hypothesis = models.TextField(help_text="What you expect to happen, and why")
    status = models.CharField(max_length=12, choices=IDEA_STATUS, default="new")
    papers = models.ManyToManyField(Paper, blank=True, related_name="ideas")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status_changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("ideas:detail", args=[self.team.slug, self.pk])

    def next_statuses(self) -> list[tuple[str, str]]:
        labels = dict(IDEA_STATUS)
        return [(s, labels[s]) for s in NEXT_STATUS[self.status]]

    def move_to(self, status: str) -> None:
        if status not in NEXT_STATUS[self.status]:
            raise ValueError(f"An idea can't go from {self.status} to {status}")
        self.status = status
        self.status_changed_at = timezone.now()
        self.save(update_fields=["status", "status_changed_at", "updated_at"])


class Comment(models.Model):
    """One message in a team's discussion of an idea, a paper (optionally one passage of it) or an experiment."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="comments")
    body = models.TextField()
    idea = models.ForeignKey(Idea, null=True, blank=True, on_delete=models.CASCADE, related_name="comments")
    paper = models.ForeignKey(Paper, null=True, blank=True, on_delete=models.CASCADE, related_name="comments")
    experiment = models.ForeignKey("experiments.Experiment", null=True, blank=True, on_delete=models.CASCADE,
                                   related_name="comments")
    # set on comments about a paper passage
    page = models.PositiveIntegerField(null=True, blank=True)
    quote = models.TextField(blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(idea__isnull=False) | models.Q(paper__isnull=False)
                | models.Q(experiment__isnull=False),
                name="comment_has_a_subject",
            )
        ]

    def __str__(self) -> str:
        return f"{self.author}: {self.body[:40]}"
