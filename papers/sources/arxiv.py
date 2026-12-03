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


# The arXiv categories that make up ML, DL and AI.
ML_CATEGORIES = ["cs.LG", "cs.AI", "cs.CL", "cs.CV", "stat.ML", "cs.NE", "cs.IR", "cs.RO", "cs.MA"]
_TOKEN = re.compile(r'"([^"]+)"|(\S+)')


def build_query(query: str, since: date | None = None, ml_only: bool = True) -> str:
    """Every word must appear ("all:a AND all:b"); quoted phrases stay together.

    A bare "all:diffusion transformers" makes arXiv match either word, which buried the good results.
    """
    terms = []
    for phrase, word in _TOKEN.findall(query):
        if phrase:
            terms.append(f'all:"{phrase}"')
        elif word.upper() not in ("AND", "OR"):
            terms.append(f"all:{word}")
    q = " AND ".join(terms) or "all:*"
    if len(terms) > 1:
        q = f"({q})"
    if ml_only:
        q += " AND (" + " OR ".join(f"cat:{c}" for c in ML_CATEGORIES) + ")"
    if since:
        q += f" AND submittedDate:[{since:%Y%m%d}0000 TO 299912312359]"
    return q


def search(query: str, max_results: int = 25, *, sort: str = "relevance", since: date | None = None,
           ml_only: bool = True, start: int = 0) -> list[PaperMeta]:
    params = {
        "search_query": build_query(query, since, ml_only),
        "start": start,
        "max_results": max_results,
        "sortBy": "submittedDate" if sort == "newest" else "relevance",
        "sortOrder": "descending",
    }
    r = httpx.get(API, params=params, timeout=30, follow_redirects=True)
    r.raise_for_status()
    metas = parse_feed(r.text)
    for m in metas:
        m.sources = ["arXiv"]
    return metas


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
