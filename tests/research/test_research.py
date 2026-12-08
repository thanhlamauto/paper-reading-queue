import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from experiments.models import Experiment
from research.models import Artifact, MeetingNote
from teams.models import Membership
from teams.service import create_team
from weekly.models import WeeklyUpdate

pytestmark = pytest.mark.django_db


@pytest.fixture
def lab():
    lam = User.objects.create_user("lam", email="lam@example.com", password="x", first_name="Lâm")
    bao = User.objects.create_user("bao", email="bao@example.com", password="x", first_name="Bảo")
    team = create_team(lam, "Video lab")
    Membership.objects.create(team=team, user=bao)
    return team, lam, bao


def test_your_research_gathers_everything_you_made(client, lab):
    team, lam, _ = lab
    WeeklyUpdate.objects.create(team=team, author=lam, week="2026-W50", done="Trained the sampler", status="draft")
    Experiment.objects.create(team=team, uploaded_by=lam, run_key="r7", name="exp7", metrics={"val/fvd": 212.4})
    Artifact.objects.create(team=team, owner=lam, title="Week 50 slides", kind="slides", url="https://example.com/deck")
    note = MeetingNote.objects.create(team=team, author=lam, title="Group meeting", notes="x", status="published")
    note.attendees.add(lam)
    client.force_login(lam)
    html = client.get(reverse("research:mine", args=[team.slug])).content.decode()
    for text in ("Your research", "Trained the sampler", "Draft", "exp7", "212.4", "Week 50 slides", "Group meeting"):
        assert text in html, text


def test_teammates_see_only_what_was_shared(client, lab):
    team, lam, bao = lab
    WeeklyUpdate.objects.create(team=team, author=lam, week="2026-W50", done="secret draft", status="draft")
    WeeklyUpdate.objects.create(team=team, author=lam, week="2026-W49", done="published work", status="published")
    MeetingNote.objects.create(team=team, author=lam, title="Draft meeting", notes="x").attendees.add(lam)
    client.force_login(bao)
    html = client.get(reverse("research:mine", args=[team.slug]) + f"?m={lam.pk}").content.decode()
    assert "Lâm's research" in html and "published work" in html
    assert "secret draft" not in html and "Draft meeting" not in html


def test_outsiders_cannot_open_a_team_research_page(client, lab):
    team, *_ = lab
    client.force_login(User.objects.create_user("eve", password="x"))
    assert client.get(reverse("research:mine", args=[team.slug])).status_code == 404


def test_upload_slides_and_only_team_members_can_download(client, lab, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    team, lam, bao = lab
    client.force_login(lam)
    r = client.post(reverse("research:artifact_new", args=[team.slug]),
                    {"title": "W50 slides", "week": "2026-W50", "file": SimpleUploadedFile("deck.pdf", b"%PDF-1.4 x")})
    assert r.status_code == 302
    art = Artifact.objects.get()
    assert art.kind == "slides" and art.size == 10
    path = "/media/" + art.file.name
    client.force_login(bao)
    assert client.get(path).status_code == 200
    client.force_login(User.objects.create_user("eve", password="x"))
    assert client.get(path).status_code == 404


def test_html_files_are_refused(client, lab):
    team, lam, _ = lab
    client.force_login(lam)
    html = client.post(reverse("research:artifact_new", args=[team.slug]),
                       {"title": "x", "file": SimpleUploadedFile("x.html", b"<script>")}).content.decode()
    assert "only" in html and not Artifact.objects.exists()


def test_meeting_notes_draft_then_publish(client, lab):
    team, lam, bao = lab
    client.force_login(lam)
    r = client.post(reverse("research:meeting_new", args=[team.slug]), {
        "title": "Group meeting", "held_on": "2026-12-08", "notes": "Bảo: FVD 212", "action_items": "Bảo: 3 seeds",
        "attendees": [lam.pk, bao.pk], "action": "draft"})
    note = MeetingNote.objects.get()
    assert r.status_code == 302 and note.status == "draft" and set(note.attendees.all()) == {lam, bao}
    client.force_login(bao)
    assert client.get(note.get_absolute_url()).status_code == 404
    client.force_login(lam)
    client.post(reverse("research:meeting_edit", args=[team.slug, note.pk]), {
        "title": "Group meeting", "held_on": "2026-12-08", "notes": "Bảo: FVD 212", "attendees": [lam.pk, bao.pk],
        "action": "publish"})
    client.force_login(bao)
    html = client.get(note.get_absolute_url()).content.decode()
    assert "FVD 212" in html
    assert "Group meeting" in client.get(reverse("research:mine", args=[team.slug])).content.decode()


def test_only_the_author_edits_meeting_notes(client, lab):
    team, lam, bao = lab
    note = MeetingNote.objects.create(team=team, author=lam, title="m", notes="x", status="published")
    client.force_login(bao)
    assert client.get(reverse("research:meeting_edit", args=[team.slug, note.pk])).status_code == 404
