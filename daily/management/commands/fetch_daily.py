from django.core.management.base import BaseCommand

from daily import service


class Command(BaseCommand):
    help = "Add today's papers to each team's daily feed (arXiv by topic, plus trending lists via Firecrawl)."

    def add_arguments(self, parser):
        parser.add_argument("--team", help="Only this team's slug")

    def handle(self, *args, **opts):
        for slug, n in service.run(opts.get("team")).items():
            self.stdout.write(f"{slug}: {n} new")
