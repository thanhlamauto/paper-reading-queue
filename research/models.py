"""What a member makes besides runs and updates: uploaded artifacts (slides, figures, notebooks, data,
links) and the team's meeting notes. Together with experiments, weekly updates and overview videos they
make up the member's "Your research" page.

A member's own Claude can upload artifacts and draft meeting notes. A meeting note an agent writes stays
a draft, seen only by its author, until the author publishes it on the site.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from teams.models import Team, WithTeam

SOURCES = [("web", "On the site"), ("agent", "By the member's Claude")]


class Artifact(models.Model):
    KINDS = [
        ("slides", "Slides"),
        ("figure", "Figure"),
        ("notebook", "Notebook"),
        ("doc", "Document"),
        ("data", "Data"),
        ("video", "Video"),
        ("link", "Link"),
        ("other", "Other"),
    ]

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="artifacts")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="artifacts")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=KINDS, default="other")
    file = models.FileField(upload_to="artifacts/", blank=True)
    url = models.URLField(blank=True, help_text="A link instead of a file, e.g. a Google Slides deck or a W&B report")
    description = models.TextField(blank=True)
    week = models.CharField(max_length=8, blank=True, help_text="ISO week it belongs to, e.g. 2026-W50")
    experiment = models.ForeignKey("experiments.Experiment", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="artifacts")
    idea = models.ForeignKey("ideas.Idea", null=True, blank=True, on_delete=models.SET_NULL, related_name="artifacts")
    source = models.CharField(max_length=10, choices=SOURCES, default="web")
    size = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["team", "owner", "-created_at"], name="artifact_owner_recent")]

    def __str__(self) -> str:
        return self.title

    @property
    def href(self) -> str:
        return self.file.url if self.file else self.url

    @property
    def extension(self) -> str:
        name = self.file.name if self.file else ""
        return name.rsplit(".", 1)[-1].lower() if "." in name else ""

    @property
    def is_image(self) -> bool:
        return self.extension in {"png", "jpg", "jpeg", "gif", "webp", "svg"}

    @property
    def is_pdf(self) -> bool:
        return self.extension == "pdf"


class MeetingNote(models.Model):
    STATUS = [("draft", "Draft"), ("published", "Published")]

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="meetings")
    objects = WithTeam()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="meeting_notes")
    title = models.CharField(max_length=200)
    held_on = models.DateField(default=timezone.localdate)
    attendees = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="meetings_attended")
    notes = models.TextField(blank=True, help_text="What was discussed")
    decisions = models.TextField(blank=True)
    action_items = models.TextField(blank=True, help_text="One per line; start with a name, e.g. 'Bảo: rerun exp7'")
    experiments = models.ManyToManyField("experiments.Experiment", blank=True, related_name="meetings")
    papers = models.ManyToManyField("papers.Paper", blank=True, related_name="meetings")
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    source = models.CharField(max_length=10, choices=SOURCES, default="web")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-held_on", "-created_at"]

    def __str__(self) -> str:
        return f"{self.held_on}: {self.title}"

    def get_absolute_url(self) -> str:
        return reverse("research:meeting", args=[self.team.slug, self.pk])

    @property
    def is_empty(self) -> bool:
        return not (self.notes.strip() or self.decisions.strip() or self.action_items.strip())

    def publish(self) -> None:
        if self.is_empty:
            raise ValueError("Write the notes, a decision or an action item before publishing")
        self.status = "published"
        self.published_at = self.published_at or timezone.now()
        self.save()

    @classmethod
    def visible_to(cls, user, team):
        """Published notes, plus the user's own drafts."""
        return cls.objects.filter(team=team).filter(models.Q(status="published") | models.Q(author=user))
