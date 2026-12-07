from pathlib import Path

import pymupdf
import pytest

from papers import figures
from papers.models import Metric, Paper, ResultTable
from videos.pipeline.scene_plan import _skeleton, results_chart
from videos.pipeline.scenes import split_shape


def _pdf_with_figure(path):
    """One page with a drawn diagram, its caption below, and a sub-title set as text just above it."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((150, 95), "Encoder block", fontsize=10)
    for i in range(3):
        page.draw_rect(pymupdf.Rect(150, 110 + i * 80, 400, 160 + i * 80), color=(0, 0, 1), fill=(0.8, 0.8, 1))
        page.draw_line((275, 160 + i * 80), (275, 190 + i * 80))
    page.insert_textbox(pymupdf.Rect(100, 360, 500, 400), "Figure 1: The model. It has three blocks.", fontsize=10)
    page.insert_textbox(pymupdf.Rect(100, 420, 500, 700), "Body text of the paper. " * 30, fontsize=10)
    doc.save(path)


def test_figures_are_cut_from_their_captions(tmp_path):
    pdf = tmp_path / "p.pdf"
    _pdf_with_figure(pdf)
    [fig] = figures.extract(str(pdf), tmp_path)
    assert fig["label"] == "Figure 1"
    assert fig["caption"] == "The model"
    assert fig["page"] == 1
    assert (tmp_path / "figure0.png").read_bytes()[:4] == b"\x89PNG"


@pytest.mark.parametrize("shape, dims", [
    ("B x N x 512", ["B", "N", "512"]),
    ("(B, 3, 224, 224)", ["B", "3", "224", "224"]),
    ("B × 197 × 768", ["B", "197", "768"]),
    ("max_len x d_model", ["max_len", "d_model"]),
])
def test_split_shape(shape, dims):
    assert split_shape(shape) == dims


@pytest.mark.django_db
def test_results_become_a_bar_chart_with_the_best_highlighted():
    p = Paper.objects.create(arxiv_id="1", title="T", pdf_url="x", summary={"summary": [{"text": "Fast.", "source_page": 1}]})
    ResultTable.objects.create(paper=p, caption="Table 2", columns=["Model", "BLEU", "Cost"],
                               rows=[["ConvS2S", "25.16", "1e19"], ["Transformer (big)", "28.4", "2.3e19"], ["GNMT", "24.6", "-"]], source_page=8)
    Metric.objects.create(paper=p, name="BLEU", higher_is_better=True, explanation="overlap", source_page=8)
    chart = results_chart(p)
    assert chart["metric"] == "BLEU"
    assert [b["value"] for b in chart["bars"]] == [25.16, 28.4, 24.6]
    assert chart["bars"][chart["best"]]["label"] == "Transformer (big)"
    kinds = [s.kind for s in _skeleton(p, "high_level")]
    assert kinds == ["title", "statement", "block_diagram", "chart", "recap"]
    recap = _skeleton(p, "high_level")[-1]
    assert recap.data["number"] == "28.4"


@pytest.mark.django_db
def test_lower_is_better_picks_the_smallest():
    p = Paper.objects.create(arxiv_id="2", title="T", pdf_url="x")
    ResultTable.objects.create(paper=p, caption="FID", columns=["Model", "FID"], rows=[["A", "3.2"], ["B", "2.1"]], source_page=5)
    Metric.objects.create(paper=p, name="FID", higher_is_better=False, explanation="distance", source_page=5)
    chart = results_chart(p)
    assert chart["bars"][chart["best"]]["label"] == "B"


@pytest.mark.django_db
def test_figures_are_used_when_given():
    p = Paper.objects.create(arxiv_id="3", title="T", pdf_url="x")
    figs = [{"path": "/a.png", "label": "Figure 1", "caption": "Model", "page": 3},
            {"path": "/b.png", "label": "Figure 2", "caption": "Attention", "page": 4}]
    scenes = _skeleton(p, "detailed", figs)
    assert scenes[0].data["image"] == "/a.png"
    assert [s.kind for s in scenes if s.kind == "figure"] == ["figure", "figure"]


@pytest.mark.django_db
def test_long_table_keeps_the_papers_own_rows_listed_last():
    """Attention's Table 2 lists 8 baselines, then Transformer base and big; the chart must keep those."""
    p = Paper.objects.create(arxiv_id="4", title="T", pdf_url="x")
    rows = [[f"Baseline {i}", f"{23 + i * 0.3:.2f}"] for i in range(8)] + [["Transformer (base)", "27.3"], ["Transformer (big)", "28.4"]]
    ResultTable.objects.create(paper=p, caption="Table 2", columns=["Model", "BLEU EN-DE"], rows=rows, source_page=8)
    Metric.objects.create(paper=p, name="BLEU", higher_is_better=True, explanation="overlap", source_page=8)
    chart = results_chart(p)
    labels = [b["label"] for b in chart["bars"]]
    assert len(labels) == 8
    assert labels[-2:] == ["Transformer (base)", "Transformer (big)"]
    assert chart["bars"][chart["best"]]["text"] == "28.4"


@pytest.mark.django_db
def test_deleting_a_video_removes_its_files(settings):
    from django.core.files.base import ContentFile

    from videos.models import Video
    p = Paper.objects.create(arxiv_id="5", title="T", pdf_url="x")
    v = Video(paper=p, mode="detailed")
    v.mp4.save("5-detailed.mp4", ContentFile(b"x"), save=False)
    v.save()
    path = Path(v.mp4.path)
    assert path.exists()
    v.delete()
    assert not path.exists()
