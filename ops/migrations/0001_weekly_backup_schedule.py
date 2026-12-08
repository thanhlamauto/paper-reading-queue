from datetime import UTC, datetime, time, timedelta

from django.db import migrations


def add_schedule(apps, schema_editor):
    # Sundays 19:00 UTC (02:00 Monday in Vietnam), when nobody is writing updates
    now = datetime.now(UTC)
    first = datetime.combine(now.date() + timedelta(days=(6 - now.weekday()) % 7), time(19, 0), tzinfo=UTC)
    if first <= now:
        first += timedelta(days=7)
    apps.get_model("django_q", "Schedule").objects.get_or_create(
        name="weekly-db-backup",
        defaults={"func": "ops.backup.make_backup", "schedule_type": "W", "next_run": first},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="weekly-db-backup").delete()


class Migration(migrations.Migration):
    dependencies = [("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
