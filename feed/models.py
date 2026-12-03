from django.db import models


class FeedSource(models.Model):
    """An X account the admin follows for the shared daily feed (UC14)."""

    handle = models.CharField(max_length=50, unique=True)
    field = models.CharField(max_length=80, help_text="Research field, matched against readers' profiles")
    active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"@{self.handle}"


class FeedPost(models.Model):
    source = models.ForeignKey(FeedSource, on_delete=models.CASCADE, related_name="posts")
    post_id = models.CharField(max_length=40, unique=True)
    text = models.TextField()
    url = models.URLField(blank=True)
    posted_at = models.DateTimeField()
    arxiv_id = models.CharField(max_length=32, null=True, blank=True)

    class Meta:
        ordering = ["-posted_at"]
