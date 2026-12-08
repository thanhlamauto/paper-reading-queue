"""The VideoJob state machine (report: state machine diagram).

The narration is recorded before animating, so every scene can be timed to its audio.
"""
from .models import VideoJob

TRANSITIONS = {
    "queued": {"scripting"},
    "scripting": {"voicing", "failed"},
    "voicing": {"rendering", "failed"},
    "rendering": {"ready", "failed"},
    "failed": {"queued"},
    "ready": set(),
}


class IllegalTransition(Exception):
    pass


def advance(job: VideoJob, to: str, error: str = "") -> VideoJob:
    if to not in TRANSITIONS[job.state]:
        raise IllegalTransition(f"{job.state} → {to} is not allowed")
    job.state = to
    job.error = error
    job.save(update_fields=["state", "error", "updated_at"])
    return job
