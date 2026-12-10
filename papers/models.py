from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from django.db import models


@dataclass
class PaperMeta:
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    pdf_url: str
    published: date | None
    categories: list[str] = field(default_factory=list)
    citations: int | None = None  # from Semantic Scholar or OpenAlex; arXiv has none
    sources: list[str] = field(default_factory=list)  # which search engines returned it


class Paper(models.Model):
    CARD_STATUS = [("none", "Not built"), ("pending", "Building"), ("ready", "Ready"), ("failed", "Failed")]

    arxiv_id = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=500)
    authors = models.JSONField(default=list)
    abstract = models.TextField(blank=True)
    pdf_url = models.URLField(max_length=300)
    published = models.DateField(null=True, blank=True)
    categories = models.JSONField(default=list)
    pdf_file = models.FileField(upload_to="pdfs/", null=True, blank=True)
    page_count = models.PositiveIntegerField(default=0)
    card_status = models.CharField(max_length=10, choices=CARD_STATUS, default="none")
    card_error = models.TextField(blank=True)
    card_started_at = models.DateTimeField(null=True, blank=True)  # when the current card build was queued
    # {"summary": [...], "motivation": [...], "analysis": [...]}, each item {"text", "source_page"}
    summary = models.JSONField(null=True, blank=True)
    # A picture of the paper's main figure, shown on the explore page.
    thumbnail = models.FileField(upload_to="thumbs/", null=True, blank=True)
    # Papers this one builds on, from Semantic Scholar: [{"arxiv_id", "title", "year", "citations"}]
    related = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published"]

    def __str__(self) -> str:
        return f"{self.arxiv_id}: {self.title}"

    @property
    def headline(self) -> str:
        """First sentence of the card's summary, or the start of the abstract."""
        items = (self.summary or {}).get("summary") or []
        if items:
            return items[0]["text"]
        return self.abstract[:220] + ("…" if len(self.abstract) > 220 else "")

    @property
    def abs_url(self) -> str:
        return f"https://arxiv.org/abs/{self.arxiv_id}"

    @classmethod
    def from_meta(cls, meta: PaperMeta) -> Paper:
        paper, _ = cls.objects.get_or_create(
            arxiv_id=meta.arxiv_id,
            defaults={
                "title": meta.title,
                "authors": meta.authors,
                "abstract": meta.abstract,
                "pdf_url": meta.pdf_url,
                "published": meta.published,
                "categories": meta.categories,
            },
        )
        return paper


class Component(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="components")
    order = models.PositiveIntegerField()
    name = models.CharField(max_length=200)
    description = models.TextField()
    input_shape = models.CharField(max_length=200, blank=True)
    output_shape = models.CharField(max_length=200, blank=True)
    source_page = models.PositiveIntegerField()

    class Meta:
        ordering = ["order"]


class ResultTable(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="result_tables")
    caption = models.TextField()
    columns = models.JSONField(default=list)
    rows = models.JSONField(default=list)
    source_page = models.PositiveIntegerField()


class Metric(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="metrics")
    name = models.CharField(max_length=100)
    higher_is_better = models.BooleanField(null=True)
    explanation = models.TextField()
    source_page = models.PositiveIntegerField()


class Trending(models.Model):
    """A paper the ML community is reading now, from Hugging Face daily papers and alphaXiv. Fills Explore."""

    paper = models.OneToOneField(Paper, on_delete=models.CASCADE, related_name="trending")
    first_seen = models.DateField()
    last_seen = models.DateField(db_index=True)
    rank = models.PositiveIntegerField(default=999, help_text="Best rank on the last day it was seen, from 1")
    upvotes = models.PositiveIntegerField(default=0, help_text="Hugging Face upvotes")
    sources = models.JSONField(default=list, blank=True)  # e.g. ["Hugging Face", "alphaXiv"]
    ai_summary = models.TextField(blank=True)  # Hugging Face's one-line summary, shown until our card exists
    thumb_url = models.URLField(max_length=300, blank=True)
    github_url = models.URLField(max_length=300, blank=True)
    keywords = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-last_seen", "rank"]

    def __str__(self) -> str:
        return f"{self.last_seen} #{self.rank} {self.paper.arxiv_id}"
