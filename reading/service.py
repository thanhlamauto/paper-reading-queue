from django.db import transaction

from cards.tasks import enqueue_card
from papers.models import Paper, PaperMeta

from .models import QueueItem


def add_to_queue(user, meta: PaperMeta) -> QueueItem:
    """Put a paper in the reader's queue and start building its card if nobody has yet."""
    with transaction.atomic():
        paper = Paper.from_meta(meta)
        item, _ = QueueItem.objects.get_or_create(user=user, paper=paper)
        needs_card = Paper.objects.filter(pk=paper.pk, card_status__in=["none", "failed"]).update(card_status="pending")
    if needs_card:
        enqueue_card(paper.pk)
    return item
