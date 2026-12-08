import json

import pytest
from django.contrib.auth.models import User
from django.urls import reverse

from experiments.models import Experiment
from llm.fake import FakeLLM
from teams.models import Membership
from teams.service import create_team
from videos.models import AgentConnection
from weekly.models import WeeklyUpdate
from weekly.weeks import Week

pytestmark = pytest.mark.django_db


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", email="lam@example.com")
    client.force_login(u)
    return u


@pytest.fixture
def team(lam):
    return create_team(lam, "Vision Lab")


def url(name, team, **q):
    return reverse(f"weekly:{name}", args=[team.slug]) + ("?w=" + q["w"] if q else "")


def test_draft_is_private_until_published(client, team, lam):
    bao = User.objects.create_user("bao", email="bao@example.com")
    Membership.objects.create(team=team, user=bao)
    client.post(url("update", team), {"done": "- Tried sparse attention", "results": "", "next": "", "blockers": "", "action": "save"})
    upd = WeeklyUpdate.objects.get()
    assert upd.status == "draft" and upd.week == str(Week.current())
    client.force_login(bao)
    assert "Tried sparse attention" not in client.get(url("week", team)).content.decode()
    client.force_login(lam)
    client.post(url("update", team), {"done": "- Tried sparse attention", "action": "publish"})
    client.force_login(bao)
    page = client.get(url("week", team)).content.decode()
    assert "Tried sparse attention" in page and "<li>Tried sparse attention</li>" in page


def test_cannot_publish_an_empty_update(client, team):
    r = client.post(url("update", team), {"done": " ", "action": "publish"})
    assert r.status_code == 200 and "at least one section" in r.content.decode()
    assert WeeklyUpdate.objects.get().status == "draft"


def test_draft_from_my_week_fills_only_empty_sections(client, team, lam):
    Experiment.objects.create(team=team, uploaded_by=lam, run_key="r1", name="Sparse 4 heads", metrics={"fvd": 197.9})
    fake = FakeLLM.install({"FACTS (weekly update)": {"done": "- Ran Sparse 4 heads", "results": "- FVD 197.9",
                                                       "next": "", "blockers": ""}})
    client.post(url("update", team), {"done": "", "results": "", "next": "Try 8 heads", "blockers": "", "action": "draft"})
    upd = WeeklyUpdate.objects.get()
    assert upd.done == "- Ran Sparse 4 heads" and upd.results == "- FVD 197.9" and upd.next == "Try 8 heads"
    assert upd.status == "draft" and upd.source == "drafted" and list(upd.experiments.all()) == [Experiment.objects.get()]
    assert "Sparse 4 heads" in fake.prompts[0]


def test_draft_falls_back_without_a_model(client, team, lam):
    Experiment.objects.create(team=team, uploaded_by=lam, run_key="r1", name="Sparse 4 heads", metrics={"fvd": 197.9})
    client.post(url("update", team), {"action": "draft"})
    upd = WeeklyUpdate.objects.get()
    assert "Sparse 4 heads" in upd.done and "fvd 197.9" in upd.results


def test_agent_saves_a_draft_but_never_touches_a_published_update(client, team, lam):
    AgentConnection.objects.create(user=lam, key_hash=AgentConnection.hash("k"))
    api = reverse("api:update", args=[team.slug])
    def post(body):
        return client.post(api, json.dumps(body), content_type="application/json", HTTP_AUTHORIZATION="Bearer k")

    assert post({}).status_code == 400
    assert post({"done": "x", "week": "soon"}).status_code == 400
    r = post({"done": "- Ran exp7", "blockers": "OOM at 64 frames"})
    assert r.status_code == 201 and r.json()["status"] == "draft"
    upd = WeeklyUpdate.objects.get()
    assert upd.source == "agent" and upd.status == "draft"
    upd.publish()
    assert post({"done": "changed"}).status_code == 409
    upd.refresh_from_db()
    assert upd.done == "- Ran exp7"


def test_slides_show_published_updates_runs_and_asks(client, team, lam):
    Experiment.objects.create(team=team, uploaded_by=lam, run_key="r1", name="Sparse 4 heads", metrics={"fvd": 197.9},
                              curves={"loss": [[0, 2], [10, 1]]})
    WeeklyUpdate.objects.create(team=team, author=lam, week=str(Week.current()), done="- Ran it", blockers="- OOM at 64 frames",
                                status="published")
    page = client.get(url("slides", team)).content.decode()
    assert page.count('class="slide') >= 5
    assert "Ran it" in page and "Sparse 4 heads" in page and "OOM at 64 frames" in page and "<svg" in page


def test_bullets_filter_escapes():
    from weekly.templatetags.weeklytext import bullets

    assert bullets("Intro\n- a <b>\n- c\n\nEnd") == "<p>Intro</p><ul><li>a &lt;b&gt;</li><li>c</li></ul><p>End</p>"
