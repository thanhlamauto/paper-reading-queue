import json

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from experiments.charts import downsample, line_chart
from experiments.models import Experiment
from experiments.service import compare_table
from ideas.models import Comment, Idea
from teams.service import create_team
from videos.models import AgentConnection

pytestmark = pytest.mark.django_db

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", email="lam@example.com")
    client.force_login(u)
    return u


@pytest.fixture
def team(lam):
    return create_team(lam, "Vision Lab")


@pytest.fixture
def key(lam):
    AgentConnection.objects.create(user=lam, key_hash=AgentConnection.hash("k-lam"))
    return "Bearer k-lam"


def push(client, team, key, **payload):
    body = {"run_key": "exp7", "name": "Sparse attn, 4 heads", **payload}
    return client.post(reverse("api:push", args=[team.slug]), json.dumps(body), content_type="application/json",
                       HTTP_AUTHORIZATION=key)


def test_push_needs_a_known_key(client, team):
    r = push(client, team, "Bearer nope")
    assert r.status_code == 401 and not Experiment.objects.exists()


def test_push_creates_then_updates_and_moves_idea_to_testing(client, team, key, lam):
    idea = Idea.objects.create(team=team, author=lam, title="Sparse attention", hypothesis="h")
    r = push(client, team, key, idea=idea.pk, run_status="running", metrics={"val/acc": "0.8", "bad": "nan"},
             curves={"train/loss": [[0, 2.0], [10, 1.5], ["x", 1], [20, 1.2]]})
    assert r.status_code == 201
    exp = Experiment.objects.get()
    assert exp.metrics == {"val/acc": 0.8}
    assert exp.curves == {"train/loss": [[0.0, 2.0], [10.0, 1.5], [20.0, 1.2]]}
    idea.refresh_from_db()
    assert idea.status == "testing"
    r = push(client, team, key, idea=idea.pk, run_status="finished", metrics={"val/acc": 0.91})
    assert r.status_code == 200 and Experiment.objects.count() == 1
    assert Experiment.objects.get().run_status == "finished"


def test_push_rejects_bad_payloads(client, team, key):
    assert push(client, team, key, run_status="done").status_code == 400
    assert push(client, team, key, idea=99999).status_code == 400
    assert push(client, team, key, started_at="yesterday").status_code == 400
    r = client.post(reverse("api:push", args=[team.slug]), "{nope", content_type="application/json", HTTP_AUTHORIZATION=key)
    assert r.status_code == 400


def test_cannot_push_to_someone_elses_team(client, key):
    other = create_team(User.objects.create_user("bao"), "Other Lab")
    assert push(client, other, key).status_code == 404


def test_files_upload_checks_type_and_replaces_same_name(client, team, key):
    exp_id = push(client, team, key).json()["id"]
    url = reverse("api:files", args=[exp_id])
    r = client.post(url, {"files": [SimpleUploadedFile("loss.png", PNG)], "caption:loss.png": "Loss"}, HTTP_AUTHORIZATION=key)
    assert r.status_code == 200 and r.json() == {"saved": ["loss.png"]}
    client.post(url, {"files": [SimpleUploadedFile("loss.png", PNG)]}, HTTP_AUTHORIZATION=key)
    exp = Experiment.objects.get()
    assert exp.files.count() == 1 and exp.files.get().kind == "figure"
    r = client.post(url, {"files": [SimpleUploadedFile("x.svg", b"<svg/>")]}, HTTP_AUTHORIZATION=key)
    assert r.status_code == 400


def test_pages_render_for_members_only(client, team, key, lam):
    push(client, team, key, curves={"loss": [[0, 1], [1, 0.5]]}, metrics={"acc": 0.9}, config={"lr": 0.001})
    exp = Experiment.objects.get()
    page = client.get(exp.get_absolute_url()).content.decode()
    assert "Sparse attn, 4 heads" in page and "<svg" in page and "&quot;lr&quot;: 0.001" in page
    assert client.get(reverse("experiments:list", args=[team.slug])).status_code == 200
    assert "Sparse attn, 4 heads" in client.get(reverse("weekly:week", args=[team.slug])).content.decode()
    client.force_login(User.objects.create_user("stranger"))
    assert client.get(exp.get_absolute_url()).status_code == 404


def test_compare_two_runs(client, team, key):
    push(client, team, key, config={"lr": 0.001, "bs": 32}, metrics={"acc": 0.9}, curves={"loss": [[0, 1], [1, 0.5]]})
    push(client, team, key, run_key="exp8", name="Dense", config={"lr": 0.01, "bs": 32}, metrics={"acc": 0.8},
         curves={"loss": [[0, 1], [1, 0.7]]})
    ids = list(Experiment.objects.values_list("pk", flat=True))
    page = client.get(reverse("experiments:compare", args=[team.slug]), {"run": ids}).content.decode()
    assert "Dense" in page and "1 other setting match" in page and page.count('fill="none" stroke="#') == 2


def test_compare_table_lists_only_differing_config():
    a = Experiment(name="a", config={"opt": {"lr": 1, "wd": 0}}, metrics={"acc": 1})
    b = Experiment(name="b", config={"opt": {"lr": 2, "wd": 0}}, metrics={})
    t = compare_table([a, b])
    assert t["config"] == [{"name": "opt.lr", "values": [1, 2]}]
    assert t["metrics"] == [{"name": "acc", "values": [1, None]}] and t["same_config"] == 1


def test_comment_on_experiment(client, team, key, lam):
    push(client, team, key)
    exp = Experiment.objects.get()
    r = client.post(reverse("experiments:comment", args=[team.slug, exp.pk]), {"body": "Try 8 heads?"})
    assert r.status_code in (200, 302)
    assert Comment.objects.get().experiment == exp


def test_chart_helpers():
    assert line_chart([("a", [[0, 1]])]) is None
    c = line_chart([("a", [[0, 1], [10, 3]]), ("b", [[0, 2], [10, 2]])])
    assert len(c["series"]) == 2 and c["series"][0]["color"] != c["series"][1]["color"]
    pts = [[i, i] for i in range(1000)]
    d = downsample(pts, 500)
    assert len(d) == 500 and d[0] == [0, 0] and d[-1] == [999, 999]


def test_tool_files_are_served(client):
    assert b"wrd_push" in client.get(reverse("api:wrd_push")).content
    assert b"experiment-report" in client.get(reverse("api:skill")).content


def test_wrd_push_curves_and_preview(tmp_path, capsys, monkeypatch):
    import importlib.util

    from django.conf import settings

    spec = importlib.util.spec_from_file_location("wrd_push", settings.BASE_DIR / "tools" / "wrd_push.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    log = tmp_path / "metrics.csv"
    log.write_text("step,train/loss,lr,note\n0,2.0,0.1,a\n10,1.5,0.1,b\n20,,0.05,c\n")
    curves = mod.curves_from(str(log), None)
    assert curves == {"train/loss": [[0.0, 2.0], [10.0, 1.5]], "lr": [[0.0, 0.1], [10.0, 0.1], [20.0, 0.05]]}
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps({"run_key": "r1", "name": "Run 1", "metrics": {"acc": 0.9}, "curves": curves}))
    monkeypatch.setattr("sys.argv", ["wrd_push.py", "preview", str(rep)])
    mod.main()
    out = capsys.readouterr().out
    assert "Run 1" in out and "acc" in out and "3 points" in out
    # push off a terminal without --confirmed refuses and sends nothing
    monkeypatch.setenv("WRD_URL", "http://example.invalid")
    monkeypatch.setenv("WRD_KEY", "k")
    monkeypatch.setattr("sys.argv", ["wrd_push.py", "push", "--team", "t", str(rep)])
    monkeypatch.setattr(mod, "call", lambda *a, **k: pytest.fail("must not upload"))
    with pytest.raises(SystemExit) as e:
        mod.main()
    assert e.value.code == 1
