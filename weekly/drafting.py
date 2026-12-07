"""Draft a member's weekly update from what the site already knows about their week.

Uses the site's language model when one is set up; falls back to a plain listing. Never publishes and
never overwrites a section the member already wrote.
"""

import logging

from experiments.models import Experiment
from ideas.models import Comment, Idea
from llm.base import LLMError
from llm.factory import get_llm

from .models import SECTIONS, WeeklyUpdate
from .weeks import Week

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k, _ in SECTIONS},
    "required": [k for k, _ in SECTIONS],
}


def gather(team, user, week: Week) -> dict:
    start, end = week.bounds()
    runs = list(Experiment.objects.filter(team=team, uploaded_by=user, updated_at__gte=start, updated_at__lt=end)
                .select_related("idea").order_by("updated_at"))
    ideas = list(Idea.objects.filter(team=team, author=user, created_at__gte=start, created_at__lt=end))
    moved = list(Idea.objects.filter(team=team, status_changed_at__gte=start, status_changed_at__lt=end,
                                     experiments__uploaded_by=user).distinct())
    talk = list(Comment.objects.filter(team=team, author=user, created_at__gte=start, created_at__lt=end)
                .select_related("idea", "paper", "experiment")[:20])
    return {"runs": runs, "ideas": ideas, "moved": moved, "talk": talk}


def _fact_sheet(facts: dict) -> str:
    lines = []
    for e in facts["runs"]:
        m = ", ".join(f"{k}={v:.4g}" for k, v in list(e.metrics.items())[:8])
        lines.append(f"RUN {e.name} [{e.run_status}]" + (f" for idea '{e.idea.title}'" if e.idea else "")
                     + (f"; metrics: {m}" if m else "") + (f"; summary: {e.summary[:600]}" if e.summary else ""))
    for i in facts["ideas"]:
        lines.append(f"NEW IDEA {i.title}: {i.hypothesis[:300]}")
    for i in facts["moved"]:
        lines.append(f"IDEA STATUS {i.title} -> {i.get_status_display()}")
    for c in facts["talk"]:
        subject = c.idea.title if c.idea else c.paper.title if c.paper else c.experiment.name if c.experiment else ""
        lines.append(f"COMMENT on {subject}: {c.body[:200]}")
    return "\n".join(lines)


def _plain(facts: dict) -> dict:
    done = [f"- Ran {e.name}" + (f" for {e.idea.title}" if e.idea else "") + f" ({e.get_run_status_display().lower()})"
            for e in facts["runs"]]
    done += [f"- Proposed idea: {i.title}" for i in facts["ideas"]]
    results = []
    for e in facts["runs"]:
        if e.metrics:
            results.append(f"- {e.name}: " + ", ".join(f"{k} {v:.4g}" for k, v in list(e.metrics.items())[:4]))
    return {"done": "\n".join(done), "results": "\n".join(results), "next": "", "blockers": ""}


def draft(update: WeeklyUpdate) -> list[str]:
    """Fill the empty sections of update. Returns the names of the sections it filled."""
    facts = gather(update.team, update.author, Week.parse(update.week))
    sheet = _fact_sheet(facts)
    if not sheet:
        return []
    prompt = (
        "Write a researcher's weekly update for their team meeting, from the facts below. Plain, specific "
        "sentences or short '- ' bullet lines; numbers exactly as given; no hype, no invented results. "
        "done: what they worked on. results: the key numbers and what they suggest, marking guesses as guesses. "
        "next: only if the facts mention a next step, else empty. blockers: only if the facts show a failure "
        "or an open question, else empty.\n\nFACTS (weekly update)\n" + sheet
    )
    try:
        out = get_llm().complete_json(prompt, SCHEMA)
    except (LLMError, ValueError, KeyError) as exc:
        log.info("weekly draft fell back to a plain listing: %s", exc)
        out = _plain(facts)
    filled = []
    for key, _ in SECTIONS:
        text = str(out.get(key, "") or "").strip()
        if text and not getattr(update, key).strip():
            setattr(update, key, text[:5000])
            filled.append(key)
    if filled:
        update.source = "drafted" if update.source == "web" else update.source
        update.save()
        update.experiments.add(*facts["runs"])
    return filled
