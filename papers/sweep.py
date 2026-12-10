"""Card builds whose worker died (out of time or memory) never report back: mark them failed so readers can
start them again instead of watching "building" forever. Runs every 10 minutes."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Paper

STUCK_AFTER = timedelta(minutes=30)
MESSAGE = "The build stopped before it finished (the worker ran out of time or memory). Try again."


def sweep_stuck_cards() -> int:
    cutoff = timezone.now() - STUCK_AFTER
    return Paper.objects.filter(Q(card_started_at__lt=cutoff) | Q(card_started_at__isnull=True), card_status="pending").update(
        card_status="failed", card_error=MESSAGE)
