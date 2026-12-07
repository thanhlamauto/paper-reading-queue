from datetime import UTC, datetime, time, timedelta

from django.db import migrations


def add_schedule(apps, schema_editor):
    # 00:30 UTC is 07:30 in Vietnam: after arXiv's evening release, before the team's day starts
    now = datetime.now(UTC)
    first = datetime.combine(now.date(), time(0, 30), tzinfo=UTC)
    if first <= now:
        first += timedelta(days=1)
    apps.get_model("django_q", "Schedule").objects.get_or_create(
        name="daily-papers",
        defaults={"func": "daily.service.run", "schedule_type": "D", "next_run": first},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="daily-papers").delete()


class Migration(migrations.Migration):
    dependencies = [("daily", "0001_initial"), ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
