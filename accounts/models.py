from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

LEVELS = [("beginner", "Beginner"), ("intermediate", "Intermediate"), ("expert", "Expert")]


class ExpertiseProfile(models.Model):
    """What a reader works on. Ranks search results and the feed; it does not change videos."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # list of {"field": str, "level": "beginner" | "intermediate" | "expert"}
    interests = models.JSONField(default=list, blank=True)

    def fields(self) -> set[str]:
        return {i["field"].strip().lower() for i in self.interests if i.get("field", "").strip()}

    def __str__(self) -> str:
        return f"Profile of {self.user}"


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    if created:
        ExpertiseProfile.objects.get_or_create(user=instance)
