"""Research teams: who belongs to a group, and the invite links that let people join.

Everything a team discusses (ideas, experiments, weekly updates) belongs to one team and only its
members see it. Papers and their summary cards are shared by everyone.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

ROLES = [("owner", "Owner"), ("member", "Member")]


class Team(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True)
    description = models.TextField(blank=True)
    # arXiv categories or keywords the daily paper feed follows for this team, e.g. ["cs.CV", "diffusion"]
    topics = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:80] or "team"
            slug, n = base, 2
            while Team.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("teams:detail", args=[self.slug])

    def role_of(self, user) -> str | None:
        if not user.is_authenticated:
            return None
        m = self.memberships.filter(user=user).first()
        return m.role if m else None


class WithTeam(models.Manager):
    """For models whose links name their team's slug: load the team in the same query, so a list of N items
    does not run N more queries for get_absolute_url."""

    def get_queryset(self):
        return super().get_queryset().select_related("team")


class Membership(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=ROLES, default="member")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["team", "user"], name="one_membership_per_team")]
        ordering = ["joined_at"]

    def __str__(self) -> str:
        return f"{self.user} in {self.team} ({self.role})"


def _token() -> str:
    return secrets.token_urlsafe(18)


def _in_two_weeks():
    return timezone.now() + timedelta(days=14)


class Invite(models.Model):
    """A link that adds whoever opens it (after logging in) to the team, until it expires or is revoked."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invites")
    token = models.CharField(max_length=40, unique=True, default=_token)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=_in_two_weeks)
    revoked = models.BooleanField(default=False)
    uses = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def usable(self) -> bool:
        return not self.revoked and timezone.now() < self.expires_at

    def get_absolute_url(self) -> str:
        return reverse("teams:join", args=[self.token])
