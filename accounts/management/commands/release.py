"""Run once per deploy, before the new machines start (fly.toml release_command)."""
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Apply migrations and make the cache table the rate limits count in."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False)
        call_command("createcachetable")
