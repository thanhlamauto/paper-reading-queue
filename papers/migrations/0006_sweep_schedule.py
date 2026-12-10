from django.db import migrations


def add_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.get_or_create(
        name="sweep-stuck-cards", defaults={"func": "papers.sweep.sweep_stuck_cards", "schedule_type": "I", "minutes": 10})


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.filter(name="sweep-stuck-cards").delete()


class Migration(migrations.Migration):
    dependencies = [("papers", "0005_paper_card_started_at"), ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more")]
    operations = [migrations.RunPython(add_schedule, remove_schedule)]
