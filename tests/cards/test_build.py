import json
import shutil
from pathlib import Path

import pytest
from django.core.files import File
from django.urls import reverse

from cards.build import build_card
from llm import retry as retry_mod
from llm.fake import FakeLLM
from papers.models import Paper

pytestmark = pytest.mark.django_db
FIX = Path(__file__).parent.parent / "fixtures"


def load(name):
    return json.loads((FIX / "llm" / name).read_text())


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(retry_mod.time, "sleep", lambda s: None)


def make_paper(pdf="attention.pdf"):
    paper = Paper.objects.create(arxiv_id="1706.03762", title="Attention Is All You Need", pdf_url="https://arxiv.org/pdf/1706.03762.pdf", card_status="pending")
    with open(FIX / pdf, "rb") as fh:
        paper.pdf_file.save("p.pdf", File(fh))
    return paper


def test_build_card_saves_components_with_shapes():
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    paper.refresh_from_db()
    assert paper.card_status == "ready"
    assert paper.page_count == 3
    names = [c.name for c in paper.components.all()]
    assert names == ["Input embedding", "Multi-head attention", "Feed-forward network"]
    assert paper.components.get(name="Multi-head attention").input_shape == "B x N x 512"
    assert paper.metrics.get().higher_is_better is True
    assert paper.result_tables.get().rows == [["Transformer (big)", "28.4", "41.8"]]


def test_items_without_source_page_are_dropped():
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    paper.refresh_from_db()
    texts = [s["text"] for s in paper.summary["summary"]]
    assert texts == ["The Transformer replaces recurrence with attention only."]


def test_page_out_of_range_is_dropped():
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    assert not paper.components.filter(name="Phantom block").exists()


def test_no_text_layer_marks_failed_with_message():
    paper = make_paper("scanned.pdf")
    build_card(paper.pk)
    paper.refresh_from_db()
    assert paper.card_status == "failed"
    assert paper.card_error == "This PDF has no extractable text"


def test_llm_failure_marks_failed_and_allows_retry(client):
    FakeLLM.install({})  # every prompt fails
    paper = make_paper()
    build_card(paper.pk)
    paper.refresh_from_db()
    assert paper.card_status == "failed"
    assert "failed after 3 attempts" in paper.card_error
    from django.contrib.auth.models import User

    client.force_login(User.objects.create_user("lam", password="x"))
    html = client.get(reverse("cards:card", args=[paper.arxiv_id])).content.decode()
    assert "Try again" in html


def test_rebuild_replaces_old_items():
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    build_card(paper.pk)
    assert paper.components.count() == 3


def test_results_tab_empty_state(client):
    FakeLLM.install({"paper card": load("card_theory_no_results.json")})
    paper = make_paper()
    build_card(paper.pk)
    html = client.get(reverse("cards:results", args=[paper.arxiv_id])).content.decode()
    assert "No results tables found in this paper" in html
    assert "<table" not in html


def test_card_view_shows_page_links(client):
    FakeLLM.install({"paper card": load("card_attention.json")})
    paper = make_paper()
    build_card(paper.pk)
    html = client.get(reverse("cards:card", args=[paper.arxiv_id])).content.decode()
    assert "Multi-head attention" in html
    assert "p. 2" in html
    assert "B x N x 512" in html


def test_missing_key_marks_failed_with_message(settings):
    settings.LLM_BACKEND = "gemini"
    settings.GEMINI_API_KEY = ""
    paper = make_paper()
    build_card(paper.pk)
    paper.refresh_from_db()
    assert paper.card_status == "failed"
    assert "GEMINI_API_KEY" in paper.card_error
