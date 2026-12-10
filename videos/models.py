from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver

from papers.models import Paper

MODES = [("detailed", "Detailed (each component with layer dimensions)"), ("high_level", "Overview (motivation and design)")]
# Only the overview video is offered for now; detailed videos already made stay in the database.
OFFERED_MODES = ["high_level"]
STATES = [
    ("queued", "Queued"),
    ("scripting", "Writing the script"),
    ("voicing", "Recording the narration"),
    ("rendering", "Animating"),
    ("ready", "Ready"),
    ("failed", "Failed"),
]
TERMINAL = ("ready", "failed")


class VideoJob(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="video_jobs")
    mode = models.CharField(max_length=12, choices=MODES, default="high_level")
    state = models.CharField(max_length=10, choices=STATES, default="queued")
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    requested_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="video_jobs")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["paper", "mode"], condition=~Q(state__in=TERMINAL), name="one_active_job_per_paper_mode"
            )
        ]

    @property
    def is_active(self) -> bool:
        return self.state not in TERMINAL

    def __str__(self) -> str:
        return f"{self.paper.arxiv_id} · {self.mode} · {self.state}"


class Video(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="videos")
    mode = models.CharField(max_length=12, choices=MODES, default="high_level")
    mp4 = models.FileField(upload_to="videos/", blank=True)
    subtitles = models.FileField(upload_to="videos/", blank=True)
    duration_s = models.FloatField(default=0)
    # [{"title": str, "start_s": float}] so the player can jump to a component
    chapters = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["paper", "mode"], name="one_video_per_paper_mode")]


@receiver(post_delete, sender=Video)
def _delete_files(sender, instance: Video, **kwargs) -> None:
    """A remade video replaces the old one: remove its files too, so they don't pile up or clash by name."""
    for f in (instance.mp4, instance.subtitles):
        if f:
            f.delete(save=False)


class AgentConnection(models.Model):
    """A reader's own Claude, connected to the site (Bring your own Claude).

    The reader runs tools/video_agent.py on their computer, signed in to their own Claude Code. The agent
    authenticates with this key and makes the videos that reader asks for. Only a hash of the key is kept.
    """

    # A reader may connect several Claudes (Claude Code, the Claude app, the video agent): each gets its own key,
    # and making a new one leaves the others working. Disconnect removes them all.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="agents")
    key_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    MAX_PER_USER = 10

    class Meta:
        ordering = ["-created_at"]

    @staticmethod
    def hash(key: str) -> str:
        import hashlib

        return hashlib.sha256(key.encode()).hexdigest()

    @property
    def online(self) -> bool:
        from datetime import timedelta

        from django.utils import timezone

        return bool(self.last_seen_at and timezone.now() - self.last_seen_at < timedelta(minutes=5))
