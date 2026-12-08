from django.db import migrations


def add_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.get_or_create(
        name="daily-feed",
        defaults={"func": "django.core.management.call_command", "args": "'fetch_feed'", "schedule_type": "D"},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="daily-feed").delete()


class Migration(migrations.Migration):
    dependencies = [("feed", "0001_initial"), ("django_q", "0001_initial")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
