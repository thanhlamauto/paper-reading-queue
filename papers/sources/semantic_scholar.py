"""Semantic Scholar search, used as a second source. Keeps only papers that have an arXiv id."""
import time
from datetime import date

import httpx
from django.conf import settings

from papers.models import PaperMeta

API = "https://api.semanticscholar.org/graph/v1/paper/search"


def parse(data: dict) -> list[PaperMeta]:
    metas = []
    for item in data.get("data", []):
        arxiv_id = (item.get("externalIds") or {}).get("ArXiv")
        if not arxiv_id:
            continue
        metas.append(
            PaperMeta(
                arxiv_id=arxiv_id,
                title=item.get("title") or "",
                authors=[a.get("name", "") for a in item.get("authors") or []],
                abstract=item.get("abstract") or "",
                pdf_url=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                published=_date(item),
                citations=item.get("citationCount"),
                sources=["Semantic Scholar"],
            )
        )
    return metas


def _date(item: dict) -> date | None:
    if item.get("publicationDate"):
        try:
            return date.fromisoformat(item["publicationDate"])
        except ValueError:
            pass
    return date(item["year"], 1, 1) if item.get("year") else None


def search(query: str, limit: int = 25, *, since: date | None = None, ml_only: bool = True, offset: int = 0) -> list[PaperMeta]:
    params = {
        "query": query, "limit": limit, "offset": offset,
        "fields": "externalIds,title,abstract,authors,year,publicationDate,citationCount",
    }
    if since:
        params["publicationDateOrYear"] = f"{since:%Y-%m-%d}:"
    if ml_only:
        params["fieldsOfStudy"] = "Computer Science"
    headers = {"x-api-key": settings.SEMANTIC_SCHOLAR_API_KEY} if settings.SEMANTIC_SCHOLAR_API_KEY else {}
    r = httpx.get(API, params=params, headers=headers, timeout=20)
    if r.status_code == 429:  # the keyless pool is shared by everyone; one short wait often clears it
        time.sleep(1.5)
        r = httpx.get(API, params=params, headers=headers, timeout=20)
    r.raise_for_status()
    return parse(r.json())


GRAPH = "https://api.semanticscholar.org/graph/v1/paper"


def parse_references(data: dict, limit: int = 8) -> list[dict]:
    """Earlier papers this one cites that are on arXiv, most cited first."""
    refs = []
    for row in data.get("data", []):
        cited = row.get("citedPaper") or {}
        arxiv_id = (cited.get("externalIds") or {}).get("ArXiv")
        if not arxiv_id or not cited.get("title"):
            continue
        refs.append({
            "arxiv_id": arxiv_id,
            "title": cited["title"],
            "year": cited.get("year"),
            "citations": cited.get("citationCount") or 0,
        })
    refs.sort(key=lambda r: r["citations"], reverse=True)
    return refs[:limit]


def references(arxiv_id: str, limit: int = 8) -> list[dict]:
    params = {"fields": "title,year,externalIds,citationCount", "limit": 200}
    r = httpx.get(f"{GRAPH}/arXiv:{arxiv_id}/references", params=params, timeout=15)
    r.raise_for_status()
    return parse_references(r.json(), limit)
