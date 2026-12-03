"""Semantic Scholar search, used as a second source. Keeps only papers that have an arXiv id."""
from datetime import date

import httpx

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
                published=date(item["year"], 1, 1) if item.get("year") else None,
            )
        )
    return metas


def search(query: str, limit: int = 20) -> list[PaperMeta]:
    params = {"query": query, "limit": limit, "fields": "externalIds,title,abstract,authors,year"}
    r = httpx.get(API, params=params, timeout=30)
    r.raise_for_status()
    return parse(r.json())
