"""Search arXiv, Semantic Scholar and OpenAlex at once and merge what they find (UC: Search papers).

arXiv is the freshest (new papers appear the day they are posted); Semantic Scholar and OpenAlex
add citation counts and catch papers that arXiv's keyword match misses.
"""
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta

import httpx
from django.utils import timezone

from .models import PaperMeta
from .sources import arxiv, openalex, semantic_scholar

log = logging.getLogger(__name__)
PER_SOURCE = 25
SINCE = {"week": 7, "month": 31, "year": 366, "3years": 3 * 366}
SORTS = ("relevance", "newest", "cited")


@dataclass
class SearchResult:
    papers: list[PaperMeta] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)  # sources that could not be reached


def since_date(key: str, today: date | None = None) -> date | None:
    days = SINCE.get(key)
    return (today or timezone.localdate()) - timedelta(days=days) if days else None


def merge(lists: list[list[PaperMeta]]) -> tuple[list[PaperMeta], dict[str, float]]:
    """One entry per arXiv id. arXiv's own details win; citations come from whoever has them.

    Also returns a rank score per paper: its best rank in any engine, plus a small bonus for each extra
    engine that found it. (Summing ranks let follow-up papers that every engine lists outrank the original.)
    """
    merged: dict[str, PaperMeta] = {}
    score: dict[str, float] = {}
    for metas in lists:
        for rank, m in enumerate(metas):
            r = 1.0 / (60 + rank)
            score[m.arxiv_id] = max(score[m.arxiv_id], r) + 0.002 if m.arxiv_id in score else r
            have = merged.get(m.arxiv_id)
            if have is None:
                merged[m.arxiv_id] = m
                continue
            for src in m.sources:
                if src not in have.sources:
                    have.sources.append(src)
            if have.citations is None or (m.citations or 0) > have.citations:
                have.citations = m.citations if m.citations is not None else have.citations
            if not have.abstract and m.abstract:
                have.abstract = m.abstract
    return list(merged.values()), score


def _add_citations(papers: list[PaperMeta]) -> None:
    """arXiv gives no citation counts; fill them from OpenAlex so ranking and "Most cited" can use them."""
    missing = [m.arxiv_id for m in papers if m.citations is None]
    if not missing:
        return
    try:
        counts = openalex.citations(missing)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Citation lookup failed: %r", exc)
        return
    for m in papers:
        if m.citations is None and m.arxiv_id in counts:
            m.citations = counts[m.arxiv_id]


def order(papers: list[PaperMeta], score: dict[str, float], sort: str, fields: set[str], pinned: str | None = None) -> list[PaperMeta]:
    ranked = _order(papers, score, sort, fields)
    if pinned:  # the paper whose id the reader typed comes first
        ranked.sort(key=lambda m: m.arxiv_id != pinned)
    return ranked


def _order(papers: list[PaperMeta], score: dict[str, float], sort: str, fields: set[str]) -> list[PaperMeta]:
    if sort == "newest":
        return sorted(papers, key=lambda m: m.published or date.min, reverse=True)
    if sort == "cited":
        return sorted(papers, key=lambda m: m.citations or 0, reverse=True)

    def relevance(m: PaperMeta) -> float:
        text = f"{m.title} {m.abstract}".lower()
        boost = 0.004 * sum(1 for f in fields if f in text)  # the reader's fields nudge, never dominate
        # Well-cited papers rise: a short name like "REPA" matches the original and its many follow-ups,
        # and the original is usually the one the reader means.
        cited = 0.005 * math.log1p(m.citations or 0)
        return score[m.arxiv_id] + boost + cited

    return sorted(papers, key=relevance, reverse=True)


def search(query: str, *, sort: str = "relevance", since: str = "", ml_only: bool = True, page: int = 1,
           fields: set[str] | None = None) -> SearchResult:
    sort = sort if sort in SORTS else "relevance"
    after = since_date(since)
    page = max(1, page)
    calls = {
        "arXiv": lambda: arxiv.search(query, PER_SOURCE, sort=sort, since=after, ml_only=ml_only, start=(page - 1) * PER_SOURCE),
        "Semantic Scholar": lambda: semantic_scholar.search(query, PER_SOURCE, since=after, ml_only=ml_only, offset=(page - 1) * PER_SOURCE),
        "OpenAlex": lambda: openalex.search(query, PER_SOURCE, sort=sort, since=after, page=page, ml_only=ml_only),
    }
    result = SearchResult()
    found = []
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = {name: pool.submit(fn) for name, fn in calls.items()}
        for name, fut in futures.items():
            try:
                found.append(fut.result())
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                log.warning("Search source %s failed: %r", name, exc)
                result.failed.append(name)
    # A pasted arXiv id or link goes straight to that paper.
    wanted = arxiv.normalize_id(query) if page == 1 else None
    if wanted:
        try:
            exact = arxiv.fetch(wanted)
            exact.sources = ["arXiv"]
            found.insert(0, [exact])
        except (httpx.HTTPError, LookupError):
            pass
    papers, score = merge(found)
    if after:
        papers = [m for m in papers if m.published is None or m.published >= after]
    _add_citations(papers)
    result.papers = order(papers, score, sort, fields or set(), pinned=wanted)
    return result
