"""A second copy of the database, outside Postgres: every table as JSON, gzipped, in the files bucket.

Fly's Managed Postgres already keeps a daily backup for ten days (docs/backups.md). This copy is for what
that does not cover: a deleted cluster, a mistake noticed after ten days, or moving to another host. JSON
from `dumpdata` loads into any Django database of the same code version, whatever the Postgres version.
"""

import gzip
import io
import logging

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.utils import timezone

log = logging.getLogger(__name__)

FOLDER = "backups/"
# Rebuilt or throwaway data: sessions, the rate-limit cache, the job queue's history.
EXCLUDE = ["contenttypes", "auth.permission", "sessions", "admin.logentry", "django_q.task", "django_q.ormq",
           "django_q.success", "django_q.failure"]


def make_backup(keep: int | None = None) -> str:
    keep = keep if keep is not None else settings.BACKUP_KEEP
    out = io.StringIO()
    call_command("dumpdata", exclude=EXCLUDE, natural_foreign=True, natural_primary=True, stdout=out)
    data = gzip.compress(out.getvalue().encode())
    name = default_storage.save(f"{FOLDER}db-{timezone.now():%Y%m%d-%H%M%S}.json.gz", ContentFile(data))
    log.info("Database backup saved as %s (%d KB)", name, len(data) // 1024)
    _prune(keep)
    return name


def _prune(keep: int) -> None:
    try:
        _, files = default_storage.listdir(FOLDER)
    except FileNotFoundError:
        return
    backups = sorted(f for f in files if f.startswith("db-") and f.endswith(".json.gz"))
    for old in backups[:-keep] if keep > 0 else []:
        default_storage.delete(FOLDER + old)
