"""Two video agents asking for work at the same moment must never get the same job (needs Postgres)."""
import re
import threading

import pytest
from django.contrib.auth.models import User
from django.db import close_old_connections, connection, transaction
from django.test import Client
from django.urls import reverse

from papers.models import Paper
from videos.models import AgentConnection, VideoJob

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="row locks need Postgres (SQLite ignores them)"),
]


@pytest.fixture
def setup(settings):
    settings.VIDEO_BACKEND = "skill"
    lam = User.objects.create_user("lam", password="x")
    c = Client()
    c.force_login(lam)
    html = c.post(reverse("videos:connect"), {"action": "new"}, follow=True).content.decode()
    key = re.search(r"lw_[A-Za-z0-9_-]+", html).group(0)
    assert AgentConnection.objects.filter(user=lam).exists()
    jobs = []
    for i, arxiv in enumerate(["1706.03762", "2006.11239"]):
        p = Paper.objects.create(arxiv_id=arxiv, title=f"P{i}", pdf_url=f"https://arxiv.org/pdf/{arxiv}.pdf",
                                 card_status="ready", summary={})
        job = VideoJob.objects.create(paper=p, state="queued")
        job.requested_by.add(lam)
        jobs.append(job)
    return {"HTTP_AUTHORIZATION": f"Bearer {key}"}, jobs


def _claim(headers, out):
    try:
        r = Client().post(reverse("videos:agent_claim"), **headers)
        out.append(r.json()["job"] if r.status_code == 200 else None)
    finally:
        close_old_connections()


def test_a_job_locked_by_one_agent_is_skipped_by_the_other(setup):
    headers, (first, second) = setup
    locked, release = threading.Event(), threading.Event()

    def hold_first():
        try:
            with transaction.atomic():
                VideoJob.objects.select_for_update().get(pk=first.pk)
                locked.set()
                release.wait(10)
        finally:
            close_old_connections()

    holder = threading.Thread(target=hold_first)
    holder.start()
    assert locked.wait(10)
    got = []
    t = threading.Thread(target=_claim, args=(headers, got))
    t.start()
    t.join(10)
    release.set()
    holder.join(10)
    assert got == [second.pk]


def test_many_agents_at_once_each_get_a_different_job(setup):
    headers, jobs = setup
    got = []
    threads = [threading.Thread(target=_claim, args=(headers, got)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    claimed = [j for j in got if j is not None]
    assert sorted(claimed) == sorted(j.pk for j in jobs)
    assert len(got) == 6
