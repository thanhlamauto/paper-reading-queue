import pytest
from django.contrib.auth.models import User
from django.core.management import call_command

from reading.models import QueueItem

pytestmark = pytest.mark.django_db


def test_seed_demo_creates_five_queue_items(monkeypatch, capsys):
    started = []
    monkeypatch.setattr("reading.service.enqueue_card", lambda pk: started.append(pk))
    call_command("seed_demo")
    demo = User.objects.get(username="demo")
    ids = set(QueueItem.objects.filter(user=demo).values_list("paper__arxiv_id", flat=True))
    assert ids == {"1706.03762", "1512.03385", "2010.11929", "2106.09685", "2006.11239"}
    assert len(started) == 5
    assert demo.expertiseprofile.fields()
    out = capsys.readouterr().out
    assert "password" in out.lower()


def test_seed_demo_is_rerunnable(monkeypatch):
    monkeypatch.setattr("reading.service.enqueue_card", lambda pk: None)
    call_command("seed_demo")
    call_command("seed_demo")
    assert QueueItem.objects.count() == 5
