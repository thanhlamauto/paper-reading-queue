"""OpenAlex works search (free; no key needed for light use). Keeps only works that are on arXiv."""
from datetime import date

import httpx
from django.conf import settings

from papers.models import PaperMeta

API = "https://api.openalex.org/works"
ARXIV_SOURCE = "S4306400194"  # OpenAlex's id for arXiv
ML_SUBFIELDS = "1702|1707"  # OpenAlex subfields: Artificial Intelligence; Computer Vision and Pattern Recognition
SORTS = {"newest": "publication_date:desc", "cited": "cited_by_count:desc"}


def _abstract(inverted: dict | None) -> str:
    if not inverted:
        return ""
    words = sorted((pos, word) for word, positions in inverted.items() for pos in positions)
    return " ".join(word for _, word in words)


def _arxiv_id(work: dict) -> str | None:
    from papers.sources.arxiv import normalize_id

    url = (work.get("ids") or {}).get("arxiv")
    if not url:
        url = next((loc.get("landing_page_url") for loc in work.get("locations") or [] if "arxiv.org" in (loc.get("landing_page_url") or "")), None)
    return normalize_id(url) if url else None


def parse(data: dict) -> list[PaperMeta]:
    metas = []
    for work in data.get("results", []):
        arxiv_id = _arxiv_id(work)
        if not arxiv_id or not work.get("title"):
            continue
        try:
            published = date.fromisoformat(work["publication_date"]) if work.get("publication_date") else None
        except ValueError:
            published = None
        metas.append(PaperMeta(
            arxiv_id=arxiv_id,
            title=" ".join(work["title"].split()),
            authors=[a["author"]["display_name"] for a in work.get("authorships") or [] if a.get("author")],
            abstract=_abstract(work.get("abstract_inverted_index")),
            pdf_url=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
            published=published,
            citations=work.get("cited_by_count"),
            sources=["OpenAlex"],
        ))
    return metas


def search(query: str, per_page: int = 25, *, sort: str = "relevance", since: date | None = None, page: int = 1,
           ml_only: bool = True) -> list[PaperMeta]:
    filters = [f"title_and_abstract.search:{query.replace(',', ' ')}", f"locations.source.id:{ARXIV_SOURCE}"]
    if ml_only:
        filters.append(f"primary_topic.subfield.id:{ML_SUBFIELDS}")
    if since:
        filters.append(f"from_publication_date:{since:%Y-%m-%d}")
    params = {
        "filter": ",".join(filters), "per-page": per_page, "page": page,
        "select": "ids,title,publication_date,cited_by_count,authorships,locations,abstract_inverted_index",
    }
    if sort in SORTS:
        params["sort"] = SORTS[sort]
    if getattr(settings, "OPENALEX_API_KEY", ""):
        params["api_key"] = settings.OPENALEX_API_KEY
    r = httpx.get(API, params=params, timeout=20)
    r.raise_for_status()
    return parse(r.json())


def citations(arxiv_ids: list[str]) -> dict[str, int]:
    """Citation counts for arXiv papers, looked up by their arXiv DOI in one request per 50 papers."""
    counts: dict[str, int] = {}
    for i in range(0, len(arxiv_ids), 50):
        chunk = arxiv_ids[i:i + 50]
        params = {
            "filter": "doi:" + "|".join(f"10.48550/arxiv.{a}" for a in chunk),
            "per-page": 50, "select": "ids,cited_by_count",
        }
        if getattr(settings, "OPENALEX_API_KEY", ""):
            params["api_key"] = settings.OPENALEX_API_KEY
        r = httpx.get(API, params=params, timeout=15)
        r.raise_for_status()
        for work in r.json().get("results", []):
            arxiv_id = _arxiv_id(work)
            if arxiv_id:
                counts[arxiv_id] = work.get("cited_by_count") or 0
    return counts
