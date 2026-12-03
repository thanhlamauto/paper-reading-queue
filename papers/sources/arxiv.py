"""arXiv API (Paper Source actor). Free, no key; arXiv asks for at most one request every 3 seconds."""
import re
from datetime import date

import feedparser
import httpx

from papers.models import PaperMeta

API = "https://export.arxiv.org/api/query"
_ID = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def normalize_id(value: str) -> str | None:
    """Accept '1706.03762', '1706.03762v7' or an arxiv.org abs/pdf link; return the bare id."""
    value = value.strip()
    if value.startswith("http"):
        if not re.match(r"https?://(www\.)?arxiv\.org/(abs|pdf)/", value):
            return None
    match = _ID.search(value)
    return match.group(1) if match else None


def parse_feed(xml: str) -> list[PaperMeta]:
    feed = feedparser.parse(xml)
    metas = []
    for entry in feed.entries:
        arxiv_id = normalize_id(entry.id)
        if not arxiv_id:
            continue
        pdf = next((l.href for l in entry.get("links", []) if l.get("type") == "application/pdf"), "")
        if pdf and not pdf.endswith(".pdf"):
            pdf += ".pdf"
        published = None
        if entry.get("published_parsed"):
            p = entry.published_parsed
            published = date(p.tm_year, p.tm_mon, p.tm_mday)
        metas.append(
            PaperMeta(
                arxiv_id=arxiv_id,
                title=" ".join(entry.title.split()),
                authors=[a.name for a in entry.get("authors", [])],
                abstract=" ".join(entry.get("summary", "").split()),
                pdf_url=pdf.replace("http://", "https://") or f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                published=published,
                categories=[t.term for t in entry.get("tags", [])],
            )
        )
    return metas


def search(query: str, max_results: int = 20) -> list[PaperMeta]:
    params = {"search_query": f"all:{query}", "start": 0, "max_results": max_results, "sortBy": "relevance"}
    r = httpx.get(API, params=params, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return parse_feed(r.text)


def fetch(arxiv_id: str) -> PaperMeta:
    r = httpx.get(API, params={"id_list": arxiv_id}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    metas = parse_feed(r.text)
    if not metas:
        raise LookupError(f"arXiv has no paper {arxiv_id}")
    return metas[0]


def download_pdf(pdf_url: str) -> bytes:
    r = httpx.get(pdf_url, timeout=120, follow_redirects=True)
    r.raise_for_status()
    return r.content
