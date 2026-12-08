import json
import shutil
import subprocess
from pathlib import Path

import pytest

from llm.fake import FakeLLM
from papers.models import Component, Paper
from videos import tasks
from videos.models import Video, VideoJob
from videos.pipeline import compose
from videos.pipeline.scene_plan import plan_scenes

pytestmark = pytest.mark.django_db
FIX = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def paper():
    p = Paper.objects.create(
        arxiv_id="1706.03762", title="Attention Is All You Need", pdf_url="https://arxiv.org/pdf/1706.03762.pdf",
        card_status="ready",
        summary={"summary": [{"text": "Attention only.", "source_page": 1}],
                 "motivation": [{"text": "RNNs are slow to train.", "source_page": 1}], "analysis": []},
    )
    Component.objects.create(paper=p, order=0, name="Input embedding", description="Tokens to vectors", input_shape="B x N", output_shape="B x N x 512", source_page=2)
    Component.objects.create(paper=p, order=1, name="Multi-head attention", description="8 heads", input_shape="B x N x 512", output_shape="B x N x 512", source_page=2)
    Component.objects.create(paper=p, order=2, name="Mystery block", description="Shapes not stated", input_shape="", output_shape="", source_page=2)
    FakeLLM.install({"narration": json.loads((FIX / "llm" / "scenes_attention_detailed.json").read_text())})
    return p


def test_detailed_plan_has_tensor_flow_per_component(paper):
    scenes = plan_scenes(paper, "detailed")
    kinds = [s.kind for s in scenes]
    assert kinds[0] == "title"
    assert kinds.count("tensor_flow") == 2
    tf = [s for s in scenes if s.kind == "tensor_flow"]
    assert tf[0].data == {"name": "Input embedding", "input_shape": "B x N", "output_shape": "B x N x 512"}
    assert scenes[0].narration == "This video explains Attention Is All You Need."


def test_high_level_plan_has_no_tensor_flow(paper):
    kinds = [s.kind for s in plan_scenes(paper, "high_level")]
    assert "tensor_flow" not in kinds
    assert kinds.count("block_diagram") == 1


def test_plan_rejects_component_missing_shape_in_detailed(paper):
    scenes = plan_scenes(paper, "detailed")
    mystery = [s for s in scenes if s.data.get("highlight") == "Mystery block"]
    assert len(mystery) == 1
    assert mystery[0].kind == "block_diagram"
    assert "does not state the tensor shapes" in mystery[0].narration


def test_scenes_without_llm_narration_get_a_default(paper):
    scenes = plan_scenes(paper, "detailed")
    assert all(s.narration.strip() for s in scenes)


def test_srt_timestamps():
    srt = compose.to_srt(["Hello.", "World."], [1.5, 2.25])
    assert "00:00:00,000 --> 00:00:01,500" in srt
    assert "00:00:01,500 --> 00:00:03,750" in srt


@pytest.mark.slow
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_compose_two_silent_clips(tmp_path):
    clips, audios = [], []
    for i in range(2):
        c, a = tmp_path / f"c{i}.mp4", tmp_path / f"a{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=1:r=30", "-pix_fmt", "yuv420p", str(c)], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "1", str(a)], check=True)
        clips.append(c)
        audios.append(a)
    total = compose.compose(clips, audios, tmp_path / "out.mp4")
    assert abs(total - 2.0) < 0.15


def test_run_job_marks_failed_on_exception(paper, monkeypatch):
    job = VideoJob.objects.create(paper=paper)

    def boom(*a, **k):
        raise RuntimeError("manim crashed")

    monkeypatch.setattr(tasks, "synthesize", lambda text, out: 1.0)
    monkeypatch.setattr(tasks, "render_scene", boom)
    tasks.run_video_job(job.pk)
    job.refresh_from_db()
    assert job.state == "failed"
    assert "manim crashed" in job.error


def test_run_job_makes_video_with_chapters(paper, monkeypatch, tmp_path):
    job = VideoJob.objects.create(paper=paper)
    monkeypatch.setattr(tasks, "synthesize", lambda text, out: Path(out).write_bytes(b"") or 2.0)
    monkeypatch.setattr(tasks, "render_scene", lambda scene, d, out: Path(out).write_bytes(b"") or Path(out))
    monkeypatch.setattr(tasks, "compose", lambda clips, audios, out: Path(out).write_bytes(b"mp4") or 2.0 * len(clips))
    tasks.run_video_job(job.pk)
    job.refresh_from_db()
    assert job.state == "ready", job.error
    video = Video.objects.get(paper=paper, mode="high_level")
    titles = [c["title"] for c in video.chapters]
    assert titles[:3] == ["Introduction", "Motivation", "Architecture"]
    assert video.chapters[0]["start_s"] == 0
