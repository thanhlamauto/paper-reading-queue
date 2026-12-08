from django.core.management.base import BaseCommand

from ops.backup import make_backup


class Command(BaseCommand):
    help = "Save every table as gzipped JSON in the files bucket (backups/), keeping the newest BACKUP_KEEP."

    def handle(self, *args, **options):
        self.stdout.write(make_backup())
