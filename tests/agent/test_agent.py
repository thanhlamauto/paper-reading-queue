import base64
import json

import pytest
from django.contrib.auth.models import User

from research.models import Artifact, MeetingNote
from teams.models import Membership
from teams.service import create_team
from videos.models import AgentConnection
from weekly.models import WeeklyUpdate

pytestmark = pytest.mark.django_db
AUTH = {"HTTP_AUTHORIZATION": "Bearer k-lam"}


@pytest.fixture
def lab():
    lam = User.objects.create_user("lam", email="lam@example.com", password="x", first_name="Lâm")
    bao = User.objects.create_user("bao", email="bao@example.com", password="x", first_name="Bảo")
    team = create_team(lam, "Video lab")
    Membership.objects.create(team=team, user=bao)
    AgentConnection.objects.create(user=lam, key_hash=AgentConnection.hash("k-lam"))
    return team, lam, bao


def rpc(client, method, params=None, rid=1, **headers):
    body = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
    return client.post("/mcp", json.dumps(body), content_type="application/json", **{**AUTH, **headers})


MODERN = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}


def call(client, name, args):
    r = rpc(client, "tools/call", {"name": name, "arguments": args, **MODERN})
    return r.json()["result"]


def test_mcp_needs_a_key(client, lab):
    r = client.post("/mcp", "{}", content_type="application/json")
    assert r.status_code == 401 and "Bearer" in r["WWW-Authenticate"]


def test_legacy_handshake_and_tool_list(client, lab):
    r = rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    res = r.json()["result"]
    assert res["protocolVersion"] == "2025-06-18" and "tools" in res["capabilities"]
    note = client.post("/mcp", json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                       content_type="application/json", **AUTH)
    assert note.status_code == 202
    names = [t["name"] for t in rpc(client, "tools/list").json()["result"]["tools"]]
    assert {"whoami", "get_research", "draft_weekly_update", "upload_artifact", "draft_meeting_notes"} <= set(names)


def test_modern_discover_and_unsupported_version(client, lab):
    res = rpc(client, "server/discover", MODERN).json()["result"]
    assert res["resultType"] == "complete" and "2026-07-28" in res["supportedVersions"]
    assert res["_meta"]["io.modelcontextprotocol/serverInfo"]["name"]
    err = rpc(client, "tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}}).json()["error"]
    assert err["code"] == -32022 and "2026-07-28" in err["data"]["supported"]


def test_whoami_lists_only_my_teams(client, lab):
    team, *_ = lab
    create_team(User.objects.create_user("eve", password="x"), "Other lab")
    out = call(client, "whoami", {})["structuredContent"]
    assert [t["slug"] for t in out["teams"]] == [team.slug]


def test_agent_drafts_update_but_never_publishes(client, lab):
    team, lam, _ = lab
    out = call(client, "draft_weekly_update", {"team": team.slug, "done": "Ran exp7"})
    assert out["structuredContent"]["status"] == "draft"
    upd = WeeklyUpdate.objects.get(author=lam)
    assert upd.status == "draft" and upd.source == "agent"
    upd.publish()
    again = call(client, "draft_weekly_update", {"team": team.slug, "done": "Overwrite"})
    assert again["isError"] and "already published" in again["content"][0]["text"]


def test_agent_uploads_slides_and_drafts_meeting_notes(client, lab):
    team, lam, bao = lab
    out = call(client, "upload_artifact", {"team": team.slug, "title": "W50 slides", "filename": "w50.pdf",
                                           "content_base64": base64.b64encode(b"%PDF-1.4").decode(), "week": "2026-W50"})
    assert not out["isError"]
    art = Artifact.objects.get()
    assert art.kind == "slides" and art.source == "agent" and art.owner == lam
    out = call(client, "draft_meeting_notes", {"team": team.slug, "title": "Group meeting", "notes": "FVD 212",
                                               "attendees": ["Bảo", "lam@example.com"]})
    note = MeetingNote.objects.get()
    assert note.status == "draft" and set(note.attendees.all()) == {lam, bao}
    research = call(client, "get_research", {"team": team.slug})["structuredContent"]
    assert research["artifacts"][0]["title"] == "W50 slides" and research["meetings"][0]["title"] == "Group meeting"


def test_agent_cannot_reach_other_teams(client, lab):
    other = create_team(User.objects.create_user("eve", password="x"), "Other lab")
    out = call(client, "get_week", {"team": other.slug})
    assert out["isError"] and "not a member" in out["content"][0]["text"]


def test_unknown_arguments_are_refused(client, lab):
    team, *_ = lab
    out = call(client, "get_week", {"team": team.slug, "publish": True})
    assert out["isError"] and "Unknown argument" in out["content"][0]["text"]


def test_rest_mirror_and_docs(client, lab):
    team, *_ = lab
    r = client.post("/api/v1/tools/get_research", json.dumps({"team": team.slug}), content_type="application/json", **AUTH)
    assert r.status_code == 200 and r.json()["member"] == "Lâm"
    assert client.post("/api/v1/tools/get_week", "{}", content_type="application/json", **AUTH).status_code == 400
    spec = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/tools/draft_meeting_notes" in spec["paths"]
    txt = client.get("/llms.txt").content.decode()
    assert "claude mcp add" in txt and "draft_weekly_update" in txt


def test_connect_page_shows_the_mcp_command_with_a_new_key(client, lab):
    _, lam, _ = lab
    client.force_login(lam)
    html = client.post("/videos/connect/", {"action": "new"}, follow=True).content.decode()
    assert "claude mcp add --transport http --scope user weekly-research" in html and "Bearer lw_" in html
    assert "Copy prompt" in html and "/mcp/k/lw_" in html  # Claude Code prompt and Claude app connector URL
    import re

    key = re.search(r"lw_[A-Za-z0-9_-]+", html).group(0)
    client.logout()
    # Claude apps' custom connectors send no header: the key in the URL path signs in the same way
    r = client.post(f"/mcp/k/{key}", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": "whoami", "arguments": {}}}),
                    content_type="application/json")
    assert r.status_code == 200 and "video-lab" in r.content.decode() and '"isError": false' in r.content.decode()
    assert client.post("/mcp/k/lw_wrong", "{}", content_type="application/json").status_code == 401


def test_a_second_setup_or_a_reload_keeps_the_first_key_working(client, lab):
    """Lâm's case: whoami worked, then the same key was refused after the page made another key."""
    import re

    _, lam, _ = lab
    client.force_login(lam)
    r = client.post("/videos/connect/", {"action": "new"})
    assert r.status_code == 302  # shown after a redirect, so reloading can't post again
    first = re.search(r"lw_[A-Za-z0-9_-]+", client.get(r["Location"]).content.decode()).group(0)
    assert "lw_" not in client.get("/videos/connect/").content.decode()  # shown once only
    second = re.search(r"lw_[A-Za-z0-9_-]+", client.post("/videos/connect/", {"action": "new"}, follow=True).content.decode()).group(0)
    assert first != second
    client.logout()
    whoami = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}})
    for key in (first, second, first):
        assert client.post("/mcp", whoami, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {key}").status_code == 200
    r = client.post("/api/v1/tools/get_week", json.dumps({"team": "video-lab"}), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {first}")
    assert r.status_code == 200
    client.force_login(lam)
    client.post("/videos/connect/", {"action": "disconnect"})
    client.logout()
    for key in (first, second):
        assert client.post("/mcp", whoami, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {key}").status_code == 401


def test_the_setup_prompt_checks_the_key_and_says_to_restart(client, lab):
    _, lam, _ = lab
    client.force_login(lam)
    html = client.post("/videos/connect/", {"action": "new"}, follow=True).content.decode()
    assert "/api/v1/tools/whoami" in html and "claude --continue" in html


def test_every_read_tool_answers_with_real_data(client, lab):
    from daily.models import DailyItem
    from experiments.models import Experiment
    from ideas.models import Idea
    from papers.models import Paper

    team, lam, _ = lab
    paper = Paper.objects.create(arxiv_id="2612.10628", title="StudentProbe", pdf_url="https://arxiv.org/pdf/2612.10628",
                                 summary={"headline": "h", "summary": [{"text": "s", "source_page": 1}]})
    DailyItem.objects.create(team=team, paper=paper, feed_date="2026-12-08", reasons=["Matches topic"])
    idea = Idea.objects.create(team=team, author=lam, title="Cache on students", hypothesis="h")
    exp = Experiment.objects.create(team=team, uploaded_by=lam, run_key="r7", name="exp7", metrics={"fvd": 212.4},
                                    curves={"fvd": [[0, 300], [100, 212]]}, idea=idea)
    WeeklyUpdate.objects.create(team=team, author=lam, week="2026-W50", done="x", status="published")
    note = MeetingNote.objects.create(team=team, author=lam, title="m", notes="x", status="published")
    calls = {
        "whoami": {}, "get_week": {"team": team.slug, "week": "2026-W50"}, "get_daily_papers": {"team": team.slug},
        "get_paper": {"arxiv_id": "2612.10628"}, "search_site_papers": {"query": "Student"},
        "list_ideas": {"team": team.slug}, "list_experiments": {"team": team.slug, "member": "Lâm"},
        "get_experiment": {"id": exp.pk}, "get_research": {"team": team.slug, "member": "bao@example.com"},
        "list_meetings": {"team": team.slug}, "get_meeting": {"id": note.pk},
        "comment": {"team": team.slug, "body": "Nice run", "experiment_id": exp.pk},
    }
    from agent.tools import TOOLS

    reads = {t.name for t in TOOLS if not t.writes}
    assert reads <= set(calls), reads - set(calls)
    for name, args in calls.items():
        out = call(client, name, args)
        assert not out["isError"], (name, out["content"][0]["text"])
        json.dumps(out["structuredContent"])
