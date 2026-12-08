import json
import re
from datetime import datetime
from pathlib import Path

from django.utils.dateparse import parse_datetime

from papers.sources.arxiv import normalize_id

from .models import FeedPost, FeedSource

SEED = Path(__file__).parent / "fixtures" / "seed_posts.json"


def extract_arxiv_id(text: str) -> str | None:
    match = re.search(r"https?://(www\.)?arxiv\.org/(abs|pdf)/\S+", text)
    return normalize_id(match.group(0)) if match else None


def store_posts(posts: list[dict]) -> int:
    """Save new posts; skip ones already stored. Returns how many were new."""
    sources = {s.handle.lower(): s for s in FeedSource.objects.all()}
    new = 0
    for p in posts:
        source = sources.get(p["handle"].lower())
        if source is None:
            continue
        posted = p["posted_at"]
        if not isinstance(posted, datetime):
            posted = parse_datetime(posted.replace("Z", "+00:00"))
        _, created = FeedPost.objects.get_or_create(
            post_id=p["post_id"],
            defaults={
                "source": source,
                "text": p["text"],
                "url": p.get("url") or f"https://x.com/{source.handle}/status/{p['post_id']}",
                "posted_at": posted,
                "arxiv_id": extract_arxiv_id(p["text"]),
            },
        )
        new += created
    return new


def load_seed() -> int:
    data = json.loads(SEED.read_text())
    for s in data["sources"]:
        FeedSource.objects.get_or_create(handle=s["handle"], defaults={"field": s["field"]})
    return store_posts(data["posts"])
