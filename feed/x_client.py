"""X API v2 recent search. Paid per post read (about $0.005 each), so it runs once a day for everyone."""
from datetime import datetime

import httpx
from django.conf import settings

API = "https://api.x.com/2/tweets/search/recent"
MAX_QUERY = 512


def build_queries(handles: list[str]) -> list[str]:
    """Pack 'from:a OR from:b' into queries no longer than X allows."""
    queries, current = [], ""
    for h in handles:
        part = f"from:{h}"
        candidate = f"{current} OR {part}" if current else part
        if len(candidate) > MAX_QUERY:
            queries.append(current)
            current = part
        else:
            current = candidate
    if current:
        queries.append(current)
    return queries


def fetch_recent(handles: list[str], since: datetime) -> list[dict]:
    if not settings.X_BEARER_TOKEN:
        raise RuntimeError("X_BEARER_TOKEN is not set; use FEED_BACKEND=seed for the demo")
    headers = {"Authorization": f"Bearer {settings.X_BEARER_TOKEN}"}
    posts = []
    for query in build_queries(handles):
        params = {
            "query": f"({query}) -is:retweet",
            "max_results": 100,
            "start_time": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tweet.fields": "created_at,author_id",
            "expansions": "author_id",
            "user.fields": "username",
        }
        r = httpx.get(API, params=params, headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json()
        users = {u["id"]: u["username"] for u in data.get("includes", {}).get("users", [])}
        for t in data.get("data", []):
            posts.append({"post_id": t["id"], "handle": users.get(t["author_id"], ""), "text": t["text"], "posted_at": t["created_at"]})
    return posts
