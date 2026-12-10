import json
import re
import shutil
import subprocess

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from papers.models import Paper
from videos import service
from videos.models import AgentConnection, Video, VideoJob

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def skill_backend(settings):
    settings.VIDEO_BACKEND = "skill"


@pytest.fixture
def paper():
    return Paper.objects.create(arxiv_id="1706.03762", title="Attention", pdf_url="https://arxiv.org/pdf/1706.03762.pdf",
                                card_status="ready", summary={"summary": [{"text": "Attention only.", "source_page": 1}]})


@pytest.fixture
def lam():
    return User.objects.create_user("lam", password="x")


def connect(client, user):
    client.force_login(user)
    html = client.post(reverse("videos:connect"), {"action": "new"}, follow=True).content.decode()
    key = re.search(r"lw_[A-Za-z0-9_-]+", html).group(0)
    client.logout()
    return {"HTTP_AUTHORIZATION": f"Bearer {key}"}


def test_skill_backend_does_not_start_the_built_in_pipeline(paper, lam, monkeypatch):
    started = []
    monkeypatch.setattr(service, "async_task", lambda *a, **k: started.append(a))
    job = service.request_video(lam, paper)
    assert job.state == "queued" and started == []


def test_key_is_shown_once_and_stored_hashed(client, lam):
    headers = connect(client, lam)
    key = headers["HTTP_AUTHORIZATION"].split()[1]
    conn = AgentConnection.objects.get(user=lam)
    assert key.startswith("lw_") and conn.key_hash == AgentConnection.hash(key) and key not in conn.key_hash
    client.force_login(lam)
    assert key not in client.get(reverse("videos:connect")).content.decode()


def test_agent_gets_only_its_own_readers_jobs(client, paper, lam):
    other = User.objects.create_user("other", password="x")
    service.request_video(other, paper)
    headers = connect(client, lam)
    assert client.post(reverse("videos:agent_claim"), **headers).status_code == 204
    job = VideoJob.objects.get()
    job.requested_by.add(lam)
    data = client.post(reverse("videos:agent_claim"), **headers).json()
    assert data["job"] == job.pk and data["arxiv_id"] == "1706.03762"
    assert data["card"]["summary"] == ["Attention only."]
    job.refresh_from_db()
    assert job.state == "scripting"
    assert AgentConnection.objects.get(user=lam).online


def test_wrong_key_is_refused_and_door_is_closed_without_skill_backend(client, settings):
    assert client.post(reverse("videos:agent_claim"), HTTP_AUTHORIZATION="Bearer nope").status_code == 401
    settings.VIDEO_BACKEND = "pipeline"
    assert client.post(reverse("videos:agent_claim"), HTTP_AUTHORIZATION="Bearer nope").status_code == 404


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_agent_uploads_the_video(client, paper, lam, tmp_path):
    headers = connect(client, lam)
    service.request_video(lam, paper)
    job_id = client.post(reverse("videos:agent_claim"), **headers).json()["job"]
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=30",
                    "-pix_fmt", "yuv420p", str(mp4)], check=True)
    r = client.post(reverse("videos:agent_result", args=[job_id]), {
        "mp4": SimpleUploadedFile("video.mp4", mp4.read_bytes()),
        "srt": SimpleUploadedFile("video.srt", b"1\n00:00:00,000 --> 00:00:02,000\nHi\n"),
        "chapters": json.dumps([{"title": "The problem", "start_s": 0}]),
    }, **headers)
    assert r.status_code == 200, r.content
    video = Video.objects.get(paper=paper)
    assert abs(video.duration_s - 2.0) < 0.2 and video.chapters[0]["title"] == "The problem" and video.subtitles
    assert VideoJob.objects.get(pk=job_id).state == "ready"


def test_agent_reports_failure(client, paper, lam):
    headers = connect(client, lam)
    service.request_video(lam, paper)
    job_id = client.post(reverse("videos:agent_claim"), **headers).json()["job"]
    client.post(reverse("videos:agent_fail", args=[job_id]), {"error": "Remotion crashed"}, **headers)
    job = VideoJob.objects.get(pk=job_id)
    assert job.state == "failed" and "Remotion crashed" in job.error


def test_video_page_asks_to_connect_claude(client, paper, lam):
    client.force_login(lam)
    html = client.get(reverse("videos:paper", args=[paper.arxiv_id])).content.decode()
    assert "Connect your Claude" in html and "Make this video" not in html
