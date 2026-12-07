"""Background job that turns a paper PDF into its card (UC06 → UC09, UC10)."""
import logging

from django.core.files.base import ContentFile
from django.db import transaction

from llm.base import LLMError
from llm.factory import get_llm
from llm.retry import with_retry
from papers import pdf_text, thumbnail
from papers.localfile import local_path
from papers.models import Component, Metric, Paper, ResultTable
from papers.sources import arxiv

from .prompts import CARD_PROMPT, CARD_SCHEMA, page_marked_text

log = logging.getLogger(__name__)


def _with_page(items: list[dict], page_count: int) -> list[dict]:
    """Keep only items that cite a page that exists. An uncited claim is never shown."""
    kept = []
    for item in items:
        page = item.get("source_page")
        if isinstance(page, int) and 1 <= page <= page_count:
            kept.append(item)
    return kept


def _overview(sections: list[dict], page_count: int) -> list[dict]:
    kept = []
    for sec in sections or []:
        paragraphs = _with_page(sec.get("paragraphs") or [], page_count)
        if sec.get("heading") and paragraphs:
            kept.append({"heading": sec["heading"], "paragraphs": paragraphs})
    return kept


def _render_thumb(paper: Paper) -> bytes:
    with local_path(paper.pdf_file) as path:
        return thumbnail.render(path)


def _save_thumbnail(paper: Paper) -> None:
    if paper.thumbnail:
        return
    try:
        paper.thumbnail.save(f"{paper.arxiv_id}.png", ContentFile(_render_thumb(paper)), save=False)
    except Exception:  # a picture is nice to have; never fail the card for it
        log.exception("Could not make a thumbnail for %s", paper.arxiv_id)


def _fail(paper: Paper, message: str) -> None:
    paper.card_status = "failed"
    paper.card_error = message
    paper.save(update_fields=["card_status", "card_error"])


def build_card(paper_id: int) -> None:
    paper = Paper.objects.get(pk=paper_id)
    try:
        if not paper.pdf_file:
            paper.pdf_file.save(f"{paper.arxiv_id}.pdf", ContentFile(arxiv.download_pdf(paper.pdf_url)))
        with local_path(paper.pdf_file) as path:
            pages = pdf_text.extract(path)
    except pdf_text.NoTextLayer as exc:
        return _fail(paper, str(exc))
    except Exception as exc:  # network, corrupt file
        log.exception("Could not read PDF for %s", paper.arxiv_id)
        return _fail(paper, f"Could not download or read the PDF: {exc}")

    try:
        llm = get_llm()
        card = with_retry(
            lambda: llm.complete_json(CARD_PROMPT, CARD_SCHEMA, pdf_text=page_marked_text(pages)),
            schema=CARD_SCHEMA,
        )
    except LLMError as exc:
        return _fail(paper, str(exc))

    n = len(pages)
    with transaction.atomic():
        paper.components.all().delete()
        paper.result_tables.all().delete()
        paper.metrics.all().delete()
        for order, c in enumerate(_with_page(card["components"], n)):
            Component.objects.create(
                paper=paper, order=order, name=c["name"], description=c["description"],
                input_shape=c.get("input_shape") or "", output_shape=c.get("output_shape") or "",
                source_page=c["source_page"],
            )
        for t in _with_page(card["results_tables"], n):
            ResultTable.objects.create(paper=paper, caption=t["caption"], columns=t["columns"], rows=t["rows"], source_page=t["source_page"])
        for m in _with_page(card["metrics"], n):
            Metric.objects.create(paper=paper, name=m["name"], higher_is_better=m.get("higher_is_better"), explanation=m["explanation"], source_page=m["source_page"])
        paper.summary = {key: _with_page(card[key], n) for key in ("summary", "motivation", "analysis")}
        paper.summary["overview"] = _overview(card.get("overview"), n)
        _save_thumbnail(paper)
        paper.page_count = n
        paper.card_status = "ready"
        paper.card_error = ""
        paper.save()
