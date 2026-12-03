from django.db import migrations


def add_schedule(apps, schema_editor):
    Schedule = apps.get_model("django_q", "Schedule")
    Schedule.objects.get_or_create(
        name="sweep-stale-video-jobs",
        defaults={"func": "videos.service.sweep_stale", "schedule_type": "I", "minutes": 10},
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="sweep-stale-video-jobs").delete()


class Migration(migrations.Migration):
    dependencies = [("videos", "0001_initial"), ("django_q", "0001_initial")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
