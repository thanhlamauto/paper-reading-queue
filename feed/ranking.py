def rank_posts(posts, fields: set[str]) -> list:
    """Posts from sources in the reader's fields first, then newest first."""
    posts = sorted(posts, key=lambda p: p.posted_at, reverse=True)
    return sorted(posts, key=lambda p: p.source.field.lower() in fields, reverse=True)
