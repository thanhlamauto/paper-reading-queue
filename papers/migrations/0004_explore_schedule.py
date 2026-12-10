from datetime import UTC, datetime, timedelta

from django.db import migrations


def add_schedule(apps, schema_editor):
    # every 6 hours: Hugging Face's daily list fills up through the day; the first run is 10 minutes after deploy
    apps.get_model("django_q", "Schedule").objects.get_or_create(
        name="explore-trending",
        defaults={"func": "papers.explore_feed.refresh", "schedule_type": "I", "minutes": 360,
                  "next_run": datetime.now(UTC) + timedelta(minutes=10)},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="explore-trending").delete()


class Migration(migrations.Migration):
    dependencies = [("papers", "0003_trending"), ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
