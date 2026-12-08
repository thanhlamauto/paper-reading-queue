"""Each member's weekly update: what they did, what came out, what is next, where they are stuck.

A member writes it on the site, or asks for a draft (from their own runs and ideas this week, or from
their own Claude on their machine). Drafts are private to the author; only a published update is seen
by the team and goes into the meeting slides.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from teams.models import Team, WithTeam

SECTIONS = [
    ("done", "What I did"),
    ("results", "Results"),
    ("next", "Next"),
    ("blockers", "Need help with"),
]


class WeeklyUpdate(models.Model):
    STATUS = [("draft", "Draft"), ("published", "Published")]
    SOURCES = [("web", "Written on the site"), ("drafted", "Drafted on the site"), ("agent", "Drafted by the member's Claude")]

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="updates")
    objects = WithTeam()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="weekly_updates")
    week = models.CharField(max_length=8, help_text="ISO week, e.g. 2026-W50")
    done = models.TextField(blank=True)
    results = models.TextField(blank=True)
    next = models.TextField(blank=True)
    blockers = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    source = models.CharField(max_length=10, choices=SOURCES, default="web")
    experiments = models.ManyToManyField("experiments.Experiment", blank=True, related_name="updates")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-published_at", "-updated_at"]
        constraints = [models.UniqueConstraint(fields=["team", "author", "week"], name="one_update_per_member_week")]

    def __str__(self) -> str:
        return f"{self.author} {self.week}"

    @property
    def sections(self) -> list[tuple[str, str, str]]:
        return [(key, label, getattr(self, key)) for key, label in SECTIONS if getattr(self, key).strip()]

    @property
    def is_empty(self) -> bool:
        return not self.sections

    def publish(self) -> None:
        if self.is_empty:
            raise ValueError("Write at least one section before publishing")
        self.status = "published"
        self.published_at = self.published_at or timezone.now()
        self.save()

    def unpublish(self) -> None:
        self.status = "draft"
        self.save()

    def get_absolute_url(self) -> str:
        return reverse("weekly:week", args=[self.team.slug]) + f"?w={self.week}#u{self.pk}"
