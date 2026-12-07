"""Build each team's daily papers. Runs once a day (django-q schedule) or with `manage.py fetch_daily`."""

import logging
import re
import time
from datetime import timedelta

import httpx
from django.db import transaction
from django.utils import timezone

from papers.models import Paper
from papers.sources import arxiv
from teams.models import Team

from . import trending as trending_mod
from .models import DailyItem

log = logging.getLogger(__name__)
PER_DAY = 15
PER_TOPIC = 20
ARXIV_PAUSE = 3.0  # arXiv asks for one request every 3 seconds


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def topic_hits(meta, topics: list[str]) -> list[str]:
    """Topics whose every word appears in the title or abstract."""
    words = _words(f"{meta.title} {meta.abstract}")
    return [t for t in topics if _words(t) and _words(t) <= words]


def fetch_many(ids: list[str]) -> list:
    out = []
    for i in range(0, len(ids), 50):
        r = httpx.get(arxiv.API, params={"id_list": ",".join(ids[i:i + 50]), "max_results": 50}, timeout=30, follow_redirects=True)
        r.raise_for_status()
        out += arxiv.parse_feed(r.text)
        time.sleep(ARXIV_PAUSE)
    return out


def candidates(topics: list[str], trend: dict, *, pause: float = ARXIV_PAUSE) -> dict[str, dict]:
    """{arxiv_id: {"meta", "score", "reasons"}} for one team."""
    since = timezone.localdate() - timedelta(days=4)
    found: dict[str, dict] = {}
    for topic in topics[:8]:
        try:
            metas = arxiv.search(topic, max_results=PER_TOPIC, sort="newest", since=since)
        except httpx.HTTPError as exc:
            log.warning("daily: arXiv search %r failed: %s", topic, exc)
            metas = []
        for m in metas:
            found.setdefault(m.arxiv_id, {"meta": m})
        time.sleep(pause)
    if trend:
        missing = [i for i in trend if i not in found]
        try:
            for m in fetch_many(missing):
                found.setdefault(m.arxiv_id, {"meta": m})
        except httpx.HTTPError as exc:
            log.warning("daily: arXiv fetch of trending papers failed: %s", exc)
    for aid, c in found.items():
        hits = topic_hits(c["meta"], topics)
        reasons = [f"Matches topic: {t}" for t in hits]
        score = 2.0 * len(hits)
        if aid in trend:
            label, rank = trend[aid]
            reasons.append(f"Trending on {label} (#{rank})")
            score += max(0.5, 3.0 - rank / 10)
        published = c["meta"].published
        if published and (timezone.localdate() - published).days <= 2:
            score += 0.5
        c.update(score=score, reasons=reasons)
    # a trending paper far from the team's topics still shows, but a topic match must exist for plain arXiv results
    return {k: v for k, v in found.items() if v["reasons"]}


@transaction.atomic
def store(team: Team, cands: dict[str, dict], day=None) -> int:
    day = day or timezone.localdate()
    seen = set(DailyItem.objects.filter(team=team, paper__arxiv_id__in=cands).values_list("paper__arxiv_id", flat=True))
    fresh = sorted((c for k, c in cands.items() if k not in seen), key=lambda c: -c["score"])[:PER_DAY]
    for c in fresh:
        paper = Paper.from_meta(c["meta"])
        DailyItem.objects.create(team=team, paper=paper, feed_date=day, score=c["score"], reasons=c["reasons"])
    return len(fresh)


def run(team_slug: str | None = None, *, pause: float = ARXIV_PAUSE) -> dict[str, int]:
    trend = trending_mod.trending()
    teams = Team.objects.all() if not team_slug else Team.objects.filter(slug=team_slug)
    added = {}
    for team in teams:
        topics = [t.strip() for t in (team.topics or []) if t.strip()]
        added[team.slug] = store(team, candidates(topics, trend, pause=pause))
    log.info("daily papers: %s", added)
    return added
