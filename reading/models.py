from django.conf import settings
from django.db import models

from papers.models import Paper


class QueueItem(models.Model):
    STATUS = [
        ("new", "New"),
        ("skimmed", "Skimmed"),
        ("watched", "Watched"),
        ("done", "Done"),
        ("dropped", "Dropped"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="queue")
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="queue_items")
    status = models.CharField(max_length=10, choices=STATUS, default="new")
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-added_at"]
        constraints = [models.UniqueConstraint(fields=["user", "paper"], name="one_item_per_user_paper")]

    def __str__(self) -> str:
        return f"{self.user} · {self.paper.arxiv_id} · {self.status}"
