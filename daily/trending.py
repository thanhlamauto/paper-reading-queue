"""What ML researchers are reading today, scraped with Firecrawl from public paper lists."""

import logging
import re

import httpx
from django.conf import settings

log = logging.getLogger(__name__)

API = "https://api.firecrawl.dev/v2/scrape"
# (label, url) pairs; every arXiv id found on the page counts, in page order
SOURCES = [("Hugging Face daily papers", "https://huggingface.co/papers"), ("alphaXiv", "https://www.alphaxiv.org/")]
_ID = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|huggingface\.co/papers/|alphaxiv\.org/(?:abs|overview)/|\]\(/papers/|\]\(/abs/|\]\(/overview/)(\d{4}\.\d{4,5})")


def ids_in(markdown: str) -> list[str]:
    seen, out = set(), []
    for m in _ID.finditer(markdown):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            out.append(m.group(1))
    return out


def scrape(url: str) -> str:
    headers = {"Content-Type": "application/json"}
    if settings.FIRECRAWL_API_KEY:
        headers["Authorization"] = f"Bearer {settings.FIRECRAWL_API_KEY}"
    r = httpx.post(API, json={"url": url, "formats": ["markdown"], "onlyMainContent": True, "maxAge": 3600_000},
                   headers=headers, timeout=90)
    r.raise_for_status()
    return (r.json().get("data") or {}).get("markdown") or ""


def trending(limit: int = 30) -> dict[str, tuple[str, int]]:
    """{arxiv_id: (source label, rank from 1)}; the first source that lists a paper wins. Never raises."""
    if not settings.FIRECRAWL_ENABLED:
        return {}
    out: dict[str, tuple[str, int]] = {}
    for label, url in SOURCES:
        try:
            ids = ids_in(scrape(url))[:limit]
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("trending: %s failed: %s", url, exc)
            continue
        for rank, i in enumerate(ids, 1):
            out.setdefault(i, (label, rank))
    return out
