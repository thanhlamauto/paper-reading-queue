from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from feed import x_client
from feed.models import FeedSource
from feed.service import load_seed, store_posts


class Command(BaseCommand):
    help = "One shared fetch of the daily feed (run once a day)."

    def handle(self, *args, **options):
        if settings.FEED_BACKEND == "x":
            handles = list(FeedSource.objects.filter(active=True).values_list("handle", flat=True))
            posts = x_client.fetch_recent(handles, since=timezone.now() - timedelta(days=1)) if handles else []
            new = store_posts(posts)
        else:
            new = load_seed()
        self.stdout.write(f"Stored {new} new post(s) using the {settings.FEED_BACKEND} backend.")
