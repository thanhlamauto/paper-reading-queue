from django.core.management.base import BaseCommand

from papers.explore_feed import refresh


class Command(BaseCommand):
    help = "Fetch trending papers from Hugging Face daily papers and alphaXiv for the Explore page."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=2, help="Days of Hugging Face papers to fetch, counting today")
        parser.add_argument("--cards", type=int, default=None, help="Summary cards to start (default EXPLORE_CARDS_PER_DAY)")

    def handle(self, *args, days, cards, **options):
        self.stdout.write(str(refresh(days=max(1, days), cards=cards)))
