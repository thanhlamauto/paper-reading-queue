"""Everything one member made, and the two ways to add to it (artifacts, meeting notes).

Shared by the web pages, the REST API and the MCP server, so an agent and a person see and do the same.
"""

import os
import re
from datetime import date

from django.core.files.base import ContentFile
from django.db.models import Q

from experiments.models import Experiment
from videos.models import Video, VideoJob
from weekly.models import WeeklyUpdate
from weekly.weeks import Week

from .models import Artifact, MeetingNote

MAX_ARTIFACT_BYTES = 25 * 1024 * 1024
# No HTML or SVG: the site serves these files from its own address, where a script inside one could act
# as the reader.
EXTENSIONS = {
    "pdf": "slides", "pptx": "slides", "ppt": "slides", "key": "slides", "odp": "slides",
    "png": "figure", "jpg": "figure", "jpeg": "figure", "gif": "figure", "webp": "figure",
    "ipynb": "notebook",
    "md": "doc", "txt": "doc", "docx": "doc", "tex": "doc",
    "csv": "data", "json": "data", "yaml": "data", "yml": "data", "xlsx": "data", "zip": "data", "npz": "data",
    "mp4": "video", "webm": "video",
}
KINDS = {k for k, _ in Artifact.KINDS}


class Invalid(ValueError):
    """Bad input from a form, the API or an agent; the message says what to fix."""


def members_of(team):
    return [m.user for m in team.memberships.select_related("user")]


def display_name(user) -> str:
    return user.get_full_name() or (user.email.split("@")[0] if user.email else user.username)


def research_for(team, member, viewer) -> dict:
    """The member's research in this team. Drafts only when the member is looking at their own page."""
    own = member == viewer
    updates = WeeklyUpdate.objects.filter(team=team, author=member).prefetch_related("experiments")
    if not own:
        updates = updates.filter(status="published")
    updates = sorted(updates, key=lambda u: u.week, reverse=True)
    runs = list(Experiment.objects.filter(team=team, uploaded_by=member).select_related("idea__team").prefetch_related("files"))
    artifacts = list(Artifact.objects.filter(team=team, owner=member).select_related("experiment", "idea"))
    # Overview videos of papers this member asked for
    asked = VideoJob.objects.filter(requested_by=member).values_list("paper_id", "mode")
    video_q = Q(pk__in=[])
    for paper_id, mode in set(asked):
        video_q |= Q(paper_id=paper_id, mode=mode)
    videos = list(Video.objects.filter(video_q).exclude(mp4="").select_related("paper").order_by("-created_at"))
    meetings = (MeetingNote.visible_to(viewer, team).filter(Q(attendees=member) | Q(author=member))
                .distinct().select_related("author").prefetch_related("attendees"))
    if not own:
        meetings = meetings.filter(status="published")
    meetings = list(meetings)
    weeks = sorted({u.week for u in updates} | {a.week for a in artifacts if a.week}, reverse=True)
    return {
        "member": member,
        "own": own,
        "updates": updates,
        "runs": runs,
        "artifacts": artifacts,
        "slides": [a for a in artifacts if a.kind == "slides"],
        "videos": videos,
        "meetings": meetings,
        "weeks": weeks,
        "counts": {
            "updates": sum(1 for u in updates if u.status == "published"),
            "runs": len(runs),
            "artifacts": len(artifacts),
            "videos": len(videos),
            "meetings": len(meetings),
        },
    }


def _week(value) -> str:
    if not value:
        return ""
    w = Week.parse(str(value))
    if w is None:
        raise Invalid("week must look like 2026-W50")
    return str(w)


def save_artifact(team, user, *, title: str, kind: str = "", filename: str = "", data: bytes | None = None,
                  url: str = "", description: str = "", week: str = "", experiment_id=None, idea_id=None,
                  source: str = "web") -> Artifact:
    title = (title or "").strip()[:200]
    if data is None and not url:
        raise Invalid("Send a file or a link")
    if data is not None and url:
        raise Invalid("Send a file or a link, not both")
    ext = ""
    if data is not None:
        filename = os.path.basename(filename or "")[:150]
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in EXTENSIONS:
            raise Invalid(f"{filename or 'This file'}: only {', '.join(sorted(EXTENSIONS))} files")
        if len(data) > MAX_ARTIFACT_BYTES:
            raise Invalid(f"{filename} is over {MAX_ARTIFACT_BYTES // (1024 * 1024)} MB")
        if not data:
            raise Invalid(f"{filename} is empty")
    elif not re.match(r"^https?://", url):
        raise Invalid("A link must start with http:// or https://")
    kind = kind or (EXTENSIONS.get(ext) if ext else "link")
    if kind not in KINDS:
        raise Invalid(f"kind must be one of {', '.join(sorted(KINDS))}")
    exp = idea = None
    if experiment_id:
        exp = Experiment.objects.filter(team=team, pk=experiment_id).first()
        if exp is None:
            raise Invalid("No such experiment in this team")
    if idea_id:
        from ideas.models import Idea

        idea = Idea.objects.filter(team=team, pk=idea_id).first()
        if idea is None:
            raise Invalid("No such idea in this team")
    art = Artifact(team=team, owner=user, title=title or filename or url[:200], kind=kind, url=url if data is None else "",
                   description=(description or "")[:5000], week=_week(week), experiment=exp, idea=idea, source=source)
    if data is not None:
        art.size = len(data)
        art.file.save(f"{team.pk}/{filename}", ContentFile(data), save=False)
    art.save()
    return art


def _attendees(team, values) -> list:
    """Attendees given as user ids, emails or names; unknown ones are ignored."""
    members = members_of(team)
    out = []
    for v in values or []:
        v = str(v).strip().lower()
        for m in members:
            if v and v in {str(m.pk), (m.email or "").lower(), m.username.lower(), display_name(m).lower()} and m not in out:
                out.append(m)
    return out


def save_meeting(team, user, fields: dict, *, note: MeetingNote | None = None, publish: bool = False,
                 source: str = "web") -> MeetingNote:
    if note is not None and note.author != user:
        raise Invalid("Only the author can change these notes")
    note = note or MeetingNote(team=team, author=user, source=source)
    title = str(fields.get("title", note.title) or "").strip()[:200]
    if not title:
        raise Invalid("Give the meeting a title")
    note.title = title
    held = fields.get("held_on")
    if held:
        try:
            note.held_on = held if isinstance(held, date) else date.fromisoformat(str(held))
        except ValueError:
            raise Invalid("held_on must be a date like 2026-12-08") from None
    for key in ("notes", "decisions", "action_items"):
        if key in fields:
            setattr(note, key, str(fields.get(key) or "")[:20000])
    note.save()
    if "attendees" in fields:
        note.attendees.set(_attendees(team, fields["attendees"]))
    if "experiments" in fields:
        ids = [i for i in fields["experiments"] or [] if str(i).isdigit()]
        note.experiments.set(Experiment.objects.filter(team=team, pk__in=ids))
    if "papers" in fields:
        from papers.models import Paper

        note.papers.set(Paper.objects.filter(arxiv_id__in=[str(p) for p in fields["papers"] or []]))
    if publish:
        try:
            note.publish()
        except ValueError as exc:
            raise Invalid(str(exc)) from None
    return note
