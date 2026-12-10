"""Fill Explore with what ML researchers are reading: Hugging Face daily papers (a public JSON API) ranked by
upvotes, plus the arXiv ids on alphaXiv's front page (no public API, so only the ids, scraped once a day).
Runs once a day (django-q schedule) or with `manage.py refresh_explore`."""

import logging
from datetime import date, datetime, timedelta

import httpx
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from cards.tasks import enqueue_card
from daily import trending as trending_mod

from .models import Paper, PaperMeta, Trending
from .sources import arxiv

log = logging.getLogger(__name__)
HF_API = "https://huggingface.co/api/daily_papers"
HF = "Hugging Face"
AX = "alphaXiv"


def _date(value: str | None) -> date | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date() if value else None
    except ValueError:
        return None


def parse_hf(items: list[dict]) -> list[dict]:
    """HF daily_papers JSON to [{"meta", "upvotes", "ai_summary", ...}], most upvoted first."""
    out = []
    for it in items:
        p = it.get("paper") or {}
        aid = arxiv.normalize_id(p.get("id") or "")
        if not aid or not p.get("title"):
            continue
        meta = PaperMeta(
            arxiv_id=aid, title=" ".join(p["title"].split()),
            authors=[a.get("name", "") for a in p.get("authors") or [] if a.get("name")],
            abstract=" ".join((p.get("summary") or "").split()),
            pdf_url=f"https://arxiv.org/pdf/{aid}", published=_date(p.get("publishedAt")),
        )
        out.append({
            "meta": meta, "upvotes": int(p.get("upvotes") or 0), "ai_summary": (p.get("ai_summary") or "").strip(),
            "thumb_url": it.get("thumbnail") or "", "github_url": p.get("githubRepo") or "",
            "keywords": list(p.get("ai_keywords") or [])[:8],
        })
    out.sort(key=lambda x: -x["upvotes"])
    return out


def fetch_hf(day: date | None = None, limit: int = 50) -> list[dict]:
    params = {"limit": limit}
    if day:
        params["date"] = day.isoformat()
    r = httpx.get(HF_API, params=params, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return parse_hf(r.json())


def alphaxiv_ids(limit: int = 30) -> list[str]:
    """arXiv ids on alphaXiv's front page, in page order. Never raises."""
    if not settings.FIRECRAWL_ENABLED:
        return []
    url = dict((label, u) for label, u in trending_mod.SOURCES)[AX]
    try:
        return trending_mod.ids_in(trending_mod.scrape(url))[:limit]
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("explore: alphaXiv failed: %s", exc)
        return []


def ax_only_metas(ids: list[str]) -> dict[str, PaperMeta]:
    """Metadata for papers only alphaXiv lists: from our database, else from the arXiv API."""
    out = {p.arxiv_id: PaperMeta(arxiv_id=p.arxiv_id, title=p.title, authors=p.authors, abstract=p.abstract,
                                 pdf_url=p.pdf_url, published=p.published)
           for p in Paper.objects.filter(arxiv_id__in=ids)}
    missing = [i for i in ids if i not in out]
    if missing:
        from daily.service import fetch_many

        try:
            out.update({m.arxiv_id: m for m in fetch_many(missing)})
        except httpx.HTTPError as exc:
            log.warning("explore: arXiv lookup of alphaXiv papers failed: %s", exc)
    return out


@transaction.atomic
def store(day: date, hf: list[dict], ax: list[str], ax_metas: dict[str, PaperMeta]) -> list[Paper]:
    """Save one day's trending papers; returns them best first."""
    found: dict[str, dict] = {}
    for rank, h in enumerate(hf, 1):
        found[h["meta"].arxiv_id] = {**h, "rank": rank, "sources": [HF]}
    for rank, aid in enumerate(ax, 1):
        if aid in found:
            found[aid]["rank"] = min(found[aid]["rank"], rank)
            found[aid]["sources"].append(AX)
        elif aid in ax_metas:
            found[aid] = {"meta": ax_metas[aid], "rank": rank, "sources": [AX]}
    papers = []
    for f in sorted(found.values(), key=lambda v: (v["rank"], -v.get("upvotes", 0))):
        paper = Paper.from_meta(f["meta"])
        fields = {"last_seen": day, "rank": f["rank"], "sources": f["sources"]}
        for k in ("upvotes", "ai_summary", "thumb_url", "github_url", "keywords"):
            if f.get(k):
                fields[k] = f[k]
        t, created = Trending.objects.get_or_create(paper=paper, defaults={**fields, "first_seen": day})
        if not created and day >= t.last_seen:
            for k, v in fields.items():
                setattr(t, k, v)
            t.save()
        papers.append(paper)
    return papers


def build_cards(papers: list[Paper], n: int) -> int:
    """Start card builds (one model call each) for the best papers that have none, at most n a day in all runs."""
    if n <= 0 or (settings.LLM_BACKEND == "gemini" and not settings.GEMINI_API_KEY):
        return 0
    key = f"explore-cards-{timezone.localdate().isoformat()}"
    cache.add(key, 0, timeout=2 * 86400)
    started = 0
    for p in papers:
        if cache.get(key, 0) >= n:
            break
        if Paper.objects.filter(pk=p.pk, card_status="none").update(card_status="pending"):
            enqueue_card(p.pk)
            cache.incr(key)
            started += 1
    return started


def refresh(days: int = 2, cards: int | None = None) -> dict[str, int]:
    """Fetch the trending papers of the last `days` days, today included: Hugging Face's list grows through the
    day, so yesterday's full list keeps Explore full in the morning. Never raises on a source failure."""
    cards = settings.EXPLORE_CARDS_PER_DAY if cards is None else cards
    today = timezone.localdate()
    stats = {"hugging_face": 0, "alphaxiv": 0, "papers": 0, "cards": 0}
    best: list[Paper] = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        try:
            hf = fetch_hf(None if back == 0 else day)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("explore: Hugging Face failed for %s: %s", day, exc)
            hf = []
        ax = alphaxiv_ids() if back == 0 else []
        ax_metas = ax_only_metas([i for i in ax if i not in {h["meta"].arxiv_id for h in hf}])
        papers = store(day, hf, ax, ax_metas)
        stats["hugging_face"] += len(hf)
        stats["alphaxiv"] += len(ax)
        stats["papers"] += len(papers)
        if back == 0:
            best = papers
    stats["cards"] = build_cards(best, cards)
    log.info("explore refresh: %s", stats)
    return stats
