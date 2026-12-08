import gzip
import json

import pytest
from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django_q.models import Schedule

from ops.backup import make_backup

pytestmark = pytest.mark.django_db


def test_backup_holds_the_data_and_loads_back(settings):
    User.objects.create_user("lam", email="lam@example.com", password="x")
    name = make_backup()
    rows = json.loads(gzip.decompress(default_storage.open(name).read()))
    assert any(r["model"] == "auth.user" and r["fields"]["username"] == "lam" for r in rows)
    assert not any(r["model"] == "sessions.session" for r in rows)


def test_only_the_newest_backups_are_kept(settings, monkeypatch):
    from ops import backup

    stamps = iter(range(5))

    class Clock:
        @staticmethod
        def now():
            from datetime import UTC, datetime
            return datetime(2026, 12, 1 + next(stamps), tzinfo=UTC)

    monkeypatch.setattr(backup, "timezone", Clock)
    for _ in range(5):
        make_backup(keep=3)
    _, files = default_storage.listdir("backups/")
    assert sorted(files) == ["db-20261203-000000.json.gz", "db-20261204-000000.json.gz", "db-20261205-000000.json.gz"]


def test_backup_runs_weekly():
    assert Schedule.objects.get(name="weekly-db-backup").schedule_type == "W"


def test_backups_are_not_served(client):
    name = make_backup()
    assert client.get("/media/" + name).status_code == 404
