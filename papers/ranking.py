from papers.models import PaperMeta


def rank_papers(metas: list[PaperMeta], fields: set[str]) -> list[PaperMeta]:
    """Papers that mention more of the reader's fields come first; ties keep the source's order."""
    if not fields:
        return list(metas)

    def hits(meta: PaperMeta) -> int:
        text = f"{meta.title} {meta.abstract}".lower()
        return sum(1 for f in fields if f in text)

    return sorted(metas, key=hits, reverse=True)  # sorted() is stable
