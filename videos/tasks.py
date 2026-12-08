"""The background job that makes one explainer video (runs in the django-q2 worker)."""
import logging
import tempfile
from pathlib import Path

from django.core.files import File

from .models import Video, VideoJob
from .pipeline.compose import compose, to_srt
from .pipeline.scene_plan import plan_scenes
from .pipeline.scenes import render_scene
from .pipeline.voice import synthesize
from .states import advance

log = logging.getLogger(__name__)
PAD_S = 0.6  # breathing room after each line of narration


def run_video_job(job_id: int) -> None:
    job = VideoJob.objects.select_related("paper").get(pk=job_id)
    paper = job.paper
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            advance(job, "scripting")
            scenes = plan_scenes(paper, job.mode, workdir=tmp)
            advance(job, "voicing")
            audios, durations = [], []
            for i, scene in enumerate(scenes):
                wav = tmp / f"voice{i}.wav"
                durations.append(synthesize(scene.narration, wav) + PAD_S)
                audios.append(wav)

            advance(job, "rendering")
            clips = [render_scene(scene, d, tmp / f"scene{i}.mp4") for i, (scene, d) in enumerate(zip(scenes, durations, strict=True))]
            final = tmp / "video.mp4"
            total = compose(clips, audios, final)

            chapters, t = [], 0.0
            for scene, d in zip(scenes, durations, strict=True):
                chapters.append({"title": scene.title, "start_s": round(t, 2)})
                t += d
            srt = tmp / "video.srt"
            srt.write_text(to_srt([s.narration for s in scenes], durations))

            Video.objects.filter(paper=paper, mode=job.mode).delete()
            video = Video(paper=paper, mode=job.mode, duration_s=total, chapters=chapters)
            name = f"{paper.arxiv_id}-{job.mode}"
            with open(final, "rb") as fh:
                video.mp4.save(f"{name}.mp4", File(fh), save=False)
            with open(srt, "rb") as fh:
                video.subtitles.save(f"{name}.srt", File(fh), save=False)
            video.save()
        advance(job, "ready")
    except Exception as exc:
        log.exception("Video job %s failed", job_id)
        job.refresh_from_db()
        if job.state not in ("failed", "ready"):
            advance(job, "failed", error=f"{type(exc).__name__}: {exc}")
