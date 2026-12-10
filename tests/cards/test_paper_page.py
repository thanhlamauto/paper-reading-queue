import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from agent.models import ChatKey
from cards import chat as chat_mod
from cards import views as card_views
from papers.models import Paper, Trending

pytestmark = pytest.mark.django_db


@pytest.fixture
def paper():
    p = Paper.objects.create(arxiv_id="2612.09310", title="ECOS: Exploration-Calibrated On-Policy Self-Distillation",
                             authors=["C. Huang", "H. Zhang"], abstract="We calibrate exploration in self-distillation.",
                             pdf_url="https://arxiv.org/pdf/2612.09310", published=date(2026, 12, 9))
    Trending.objects.create(paper=p, first_seen=date.today(), last_seen=date.today(), rank=3, upvotes=42,
                            sources=["Hugging Face"], ai_summary="ECOS keeps exploration alive while distilling.",
                            github_url="https://github.com/example/ecos", keywords=["self-distillation"])
    return p


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", password="x")
    client.force_login(u)
    return u


def test_abstract_view_shows_the_paper_right_away(client, lam, paper):
    page = client.get(reverse("cards:card", args=[paper.arxiv_id])).content.decode()
    assert "ECOS keeps exploration alive" in page and "We calibrate exploration" in page
    assert "#3 trending on Hugging Face" in page and ">CH</span>C. Huang" in page
    assert reverse("cards:read", args=[paper.arxiv_id]) in page and "github.com/example/ecos" in page
    assert ">42<" in page and "Write the overview" in page and "@misc{huang2026ecos," in page
    assert "Paper info" in page and "compact=1" in page


def test_paper_view_has_reader_and_assistant(client, lam, paper):
    page = client.get(reverse("cards:read", args=[paper.arxiv_id])).content.decode()
    assert "pdf.worker.min.mjs" in page and reverse("cards:pdf", args=[paper.arxiv_id]) in page
    assert "Understand, challenge, or build on this paper" in page and "reproduction checklist" in page
    assert '>Open in Claude (new tab)<' in page and '>Quick answer<' in page and 'class="mode-hint' in page and "js/reader.js" in page
    assert 'data-default="site"' in page and "Connect your Claude</a> in one step" in page


def test_bibtex():
    p = Paper(arxiv_id="1706.03762", title="Attention Is All You Need", authors=["Ashish Vaswani", "Noam Shazeer"],
              published=date(2017, 6, 12), categories=["cs.CL"])
    assert card_views.bibtex(p) == ("@misc{vaswani2017attention,\n  title={Attention Is All You Need},\n"
                                    "  author={Ashish Vaswani and Noam Shazeer},\n  year={2017},\n  eprint={1706.03762},\n"
                                    "  archivePrefix={arXiv},\n  primaryClass={cs.CL},\n  url={https://arxiv.org/abs/1706.03762}\n}")


def test_building_card_polls_and_a_stuck_one_can_restart(client, lam, paper, monkeypatch):
    started = []
    monkeypatch.setattr(card_views, "enqueue_card", lambda pk: started.append(pk))
    Paper.objects.filter(pk=paper.pk).update(card_status="pending", card_started_at=timezone.now())
    page = client.get(reverse("cards:card", args=[paper.arxiv_id])).content.decode()
    assert reverse("cards:status", args=[paper.arxiv_id]) in page and "Try again" not in page
    assert client.get(reverse("cards:status", args=[paper.arxiv_id])).status_code == 204
    client.post(reverse("cards:retry", args=[paper.arxiv_id]))
    assert started == []  # still within its time: not restarted
    Paper.objects.filter(pk=paper.pk).update(card_started_at=timezone.now() - timedelta(hours=2))
    assert "Try again" in client.get(reverse("cards:card", args=[paper.arxiv_id])).content.decode()
    assert client.get(reverse("cards:status", args=[paper.arxiv_id]))["HX-Refresh"] == "true"
    client.post(reverse("cards:retry", args=[paper.arxiv_id]))
    assert started == [paper.pk]


def test_pdf_is_fetched_once_and_served_from_the_site(client, paper, monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    calls = []

    def fake_download(url):
        calls.append(url)
        return b"%PDF-1.4 fake"

    monkeypatch.setattr("papers.sources.arxiv.download_pdf", fake_download)
    r = client.get(reverse("cards:pdf", args=[paper.arxiv_id]))
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf" and b"".join(r.streaming_content) == b"%PDF-1.4 fake"
    r = client.get(reverse("cards:pdf", args=[paper.arxiv_id]) + "?download")
    assert "attachment" in r["Content-Disposition"]
    assert len(calls) == 1


class FakeStream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final


def fake_client(seen):
    events = [
        SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="mcp_tool_use", name="get_paper")),
        SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="It calibrates ")),
        SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="exploration (p. 2).")),
    ]

    def stream(**params):
        seen.update(params)
        return FakeStream(events, SimpleNamespace(stop_reason="end_turn"))

    def make(api_key):
        seen["api_key"] = api_key
        return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    return make


def post_chat(client, paper, messages, key="sk-ant-test"):
    return client.post(reverse("cards:chat", args=[paper.arxiv_id]), json.dumps({"messages": messages}),
                       content_type="application/json", HTTP_X_ANTHROPIC_KEY=key)


def test_chat_streams_claude_with_the_pdf_and_site_tools_as_the_reader(client, lam, paper, monkeypatch):
    seen = {}
    monkeypatch.setattr(chat_mod, "_client", fake_client(seen))
    r = post_chat(client, paper, [{"role": "user", "content": "What is new here?"}])
    events = [json.loads(line) for line in b"".join(r.streaming_content).decode().splitlines()]
    assert events == [{"t": "tool", "v": "get_paper"}, {"t": "text", "v": "It calibrates "},
                      {"t": "text", "v": "exploration (p. 2)."}, {"t": "done", "v": ""}]
    assert seen["api_key"] == "sk-ant-test" and seen["model"] == "claude-opus-5-5"
    doc = seen["messages"][0]["content"][0]
    assert doc["type"] == "document" and doc["source"]["url"] == "https://arxiv.org/pdf/2612.09310"
    server = seen["mcp_servers"][0]
    assert server["url"].endswith("/mcp") and seen["tools"] == [{"type": "mcp_toolset", "mcp_server_name": "site"}]
    # the minted key signs Claude in to the site's MCP server as this reader
    client.logout()
    out = client.post("/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "whoami", "arguments": {}}}),
                      content_type="application/json", HTTP_AUTHORIZATION="Bearer " + server["authorization_token"])
    assert out.status_code == 200 and "lam" in out.content.decode()


def test_chat_refuses_without_a_key_or_with_a_broken_transcript(client, lam, paper):
    assert post_chat(client, paper, [{"role": "user", "content": "hi"}], key="").status_code == 401
    assert post_chat(client, paper, [{"role": "assistant", "content": "hi"}]).status_code == 400
    assert post_chat(client, paper, [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]).status_code == 400


def test_chat_keys_expire(lam):
    key = ChatKey.mint(lam)
    assert ChatKey.user_for(key) == lam
    ChatKey.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert ChatKey.user_for(key) is None


def test_sweep_fails_builds_whose_worker_died(paper):
    from papers.sweep import sweep_stuck_cards

    Paper.objects.filter(pk=paper.pk).update(card_status="pending", card_started_at=timezone.now() - timedelta(hours=1))
    fresh = Paper.objects.create(arxiv_id="2612.00001", title="Fresh", pdf_url="https://arxiv.org/pdf/2612.00001",
                                 card_status="pending", card_started_at=timezone.now())
    assert sweep_stuck_cards() == 1
    paper.refresh_from_db()
    fresh.refresh_from_db()
    assert paper.card_status == "failed" and "Try again" in paper.card_error and fresh.card_status == "pending"


def test_abstract_latex_shows_as_text():
    from papers.templatetags.papertext import detex

    assert detex(r"\textbf{E}xploration gives $\sim$2$\times$ speedup at 95\% and $O(n^{2})$") == \
        "Exploration gives ~2× speedup at 95% and O(n^2)"
    assert detex("plain text") == "plain text"
