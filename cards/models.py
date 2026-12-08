from django.conf import settings
from django.db import models

from papers.models import Paper


class Question(models.Model):
    """A reader's question about a paper and the answer drawn from its text (Ask this paper)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="questions")
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(max_length=500)
    # [{"text", "source_page"}]; empty while the answer failed
    answer = models.JSONField(default=list)
    found_in_paper = models.BooleanField(default=True)
    error = models.CharField(max_length=300, blank=True)
    # The model call runs in the background worker; the page polls until the answer is done or failed.
    STATUS = [("pending", "Pending"), ("answering", "Answering"), ("done", "Done"), ("failed", "Failed")]
    OPEN = ("pending", "answering")
    status = models.CharField(max_length=10, choices=STATUS, default="done")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["user", "created_at"], name="question_user_day")]
