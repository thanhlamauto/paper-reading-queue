from django.db import transaction

from cards.tasks import enqueue_card
from papers.models import Paper
from papers.sources import arxiv

from .models import Comment, Idea


def paper_for(value: str) -> Paper | None:
    """The Paper for an arXiv id or link, fetched from arXiv (and its card started) the first time."""
    arxiv_id = arxiv.normalize_id(value)
    if not arxiv_id:
        return None
    paper = Paper.objects.filter(arxiv_id=arxiv_id).first()
    if paper:
        return paper
    paper = Paper.from_meta(arxiv.fetch(arxiv_id))
    if Paper.objects.filter(pk=paper.pk, card_status__in=["none", "failed"]).update(card_status="pending"):
        enqueue_card(paper.pk)
    return paper


def link_papers(idea: Idea, raw: str) -> list[str]:
    """Link every arXiv id or link in raw (comma or space separated). Returns the ones that could not be found."""
    missing = []
    for token in raw.replace(",", " ").split():
        try:
            paper = paper_for(token)
        except Exception:  # arXiv unreachable or unknown id
            paper = None
        if paper:
            idea.papers.add(paper)
        else:
            missing.append(token)
    return missing


@transaction.atomic
def add_comment(team, author, body: str, *, idea=None, paper=None, parent=None, page=None, quote="") -> Comment:
    if parent is not None and (parent.team_id != team.pk or parent.idea_id != (idea.pk if idea else None)
                               or parent.paper_id != (paper.pk if paper else None)):
        raise ValueError("A reply must be in the same discussion as its parent")
    return Comment.objects.create(team=team, author=author, body=body.strip(), idea=idea, paper=paper,
                                  parent=parent, page=page, quote=quote.strip())


def thread(team, *, idea=None, paper=None):
    """Top-level comments with their replies, oldest first."""
    qs = Comment.objects.filter(team=team, parent__isnull=True).select_related("author").prefetch_related("replies__author")
    return qs.filter(idea=idea) if idea else qs.filter(paper=paper)
