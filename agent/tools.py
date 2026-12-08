"""Everything a member's own agent can do on the site, defined once.

The MCP server (agent/mcp.py), the REST API (POST /api/v1/tools/<name>) and the docs (OpenAPI, llms.txt)
are all made from this list, so they never disagree. Each tool acts as the member whose key the agent
holds and only reaches that member's teams.

Safety rules, the same as on the site:
- Weekly updates and meeting notes written by an agent are saved as drafts. Only the member publishes.
- Experiment results are uploaded only after the member agreed to a preview (the tool says so).
- Nothing here starts, stops or changes a training run.
"""

import base64
import binascii
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from daily.models import DailyItem
from experiments import service as exp_service
from experiments.models import Experiment
from ideas.models import Idea
from papers.models import Paper
from research import service as research
from research.models import Artifact, MeetingNote
from teams.models import Team
from weekly.models import SECTIONS, WeeklyUpdate
from weekly.weeks import Week


class ToolError(ValueError):
    """The agent asked for something it cannot have or sent bad input; the message says what to fix."""


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    params: dict
    handler: Callable[..., Any]
    required: tuple = ()
    writes: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def input_schema(self) -> dict:
        return {"type": "object", "properties": self.params, "required": list(self.required), "additionalProperties": False}


TEAM = {"type": "string", "description": "Team slug, from whoami"}
WEEK = {"type": "string", "description": "ISO week like 2026-W50; default this week", "pattern": r"^\d{4}-W\d{2}$"}


class Ctx:
    """The member the agent acts for, and how to build absolute links."""

    def __init__(self, user, base_url: str):
        self.user = user
        self.base = base_url.rstrip("/")

    def url(self, path: str) -> str:
        return self.base + path

    def team(self, slug) -> Team:
        team = Team.objects.filter(slug=slug, memberships__user=self.user).first() if slug else None
        if team is None:
            raise ToolError("No such team, or you are not a member. Call whoami for your teams.")
        return team


def _name(u) -> str:
    return research.display_name(u) if u else ""


def _week(value) -> Week:
    if not value:
        return Week.current()
    w = Week.parse(str(value))
    if w is None:
        raise ToolError("week must look like 2026-W50")
    return w


def _paper(ctx, p: Paper, *, full=False) -> dict:
    out = {"arxiv_id": p.arxiv_id, "title": p.title, "authors": p.authors[:8], "published": str(p.published or ""),
           "url": ctx.url(reverse("cards:card", args=[p.arxiv_id])), "arxiv_url": p.abs_url}
    s = p.summary or {}
    if s.get("headline"):
        out["headline"] = s["headline"]
    if full:
        out["abstract"] = p.abstract
        out["card_status"] = p.card_status
        for key in ("motivation", "summary", "analysis"):
            if s.get(key):
                out[key] = [i.get("text", "") if isinstance(i, dict) else str(i) for i in s[key]]
    return out


def _exp(ctx, e: Experiment, *, full=False) -> dict:
    out = {"id": e.pk, "name": e.name, "by": _name(e.uploaded_by), "status": e.run_status, "metrics": e.metrics,
           "idea": e.idea.title if e.idea_id else None, "updated_at": e.updated_at.isoformat(),
           "url": ctx.url(e.get_absolute_url())}
    if full:
        out.update({"summary": e.summary, "config": e.config, "source": e.source,
                    "curves": {k: v[-20:] for k, v in (e.curves or {}).items()},
                    "files": [{"name": f.name, "kind": f.kind, "caption": f.caption} for f in e.files.all()]})
    return out


def _update(u: WeeklyUpdate) -> dict:
    return {"id": u.pk, "week": u.week, "by": _name(u.author), "status": u.status,
            **{k: getattr(u, k) for k, _ in SECTIONS}, "experiments": [e.pk for e in u.experiments.all()]}


def _artifact(ctx, a: Artifact) -> dict:
    href = a.href
    if a.file and href.startswith("/"):
        href = ctx.url(href)
    return {"id": a.pk, "title": a.title, "kind": a.kind, "week": a.week, "by": _name(a.owner), "url": href,
            "description": a.description, "experiment": a.experiment_id, "created_at": a.created_at.isoformat()}


def _meeting(ctx, n: MeetingNote, *, full=False) -> dict:
    out = {"id": n.pk, "title": n.title, "held_on": str(n.held_on), "status": n.status, "by": _name(n.author),
           "attendees": [_name(a) for a in n.attendees.all()], "url": ctx.url(n.get_absolute_url())}
    if full:
        out.update({"notes": n.notes, "decisions": n.decisions, "action_items": n.action_items,
                    "experiments": [e.pk for e in n.experiments.all()], "papers": [p.arxiv_id for p in n.papers.all()]})
    return out


# ---- reading -------------------------------------------------------------------------------------------

def whoami(ctx, **_):
    teams = Team.objects.filter(memberships__user=ctx.user).prefetch_related("memberships__user")
    return {
        "you": _name(ctx.user),
        "teams": [{"slug": t.slug, "name": t.name, "topics": t.topics,
                   "members": [_name(m.user) for m in t.memberships.all()],
                   "pages": {"week": ctx.url(reverse("weekly:week", args=[t.slug])),
                             "your_research": ctx.url(reverse("research:mine", args=[t.slug]))}} for t in teams],
        "this_week": str(Week.current()),
    }


def get_week(ctx, team, week=None, **_):
    t, w = ctx.team(team), _week(week)
    start, end = w.bounds()
    updates = (WeeklyUpdate.objects.filter(team=t, week=str(w)).filter(Q(status="published") | Q(author=ctx.user))
               .select_related("author").prefetch_related("experiments"))
    runs = t.experiments.filter(updated_at__gte=start, updated_at__lt=end).select_related("uploaded_by", "idea__team")
    members = [m.user for m in t.memberships.select_related("user")]
    posted = {u.author_id for u in updates if u.status == "published"}
    return {
        "team": t.slug, "week": str(w), "label": w.label(),
        "updates": [_update(u) for u in updates],
        "still_to_post": [_name(m) for m in members if m.pk not in posted],
        "runs": [_exp(ctx, e) for e in runs],
        "ideas": [{"id": i.pk, "title": i.title, "status": i.status} for i in t.ideas.exclude(status="dropped")],
        "meetings": [_meeting(ctx, n) for n in MeetingNote.visible_to(ctx.user, t)
                     .filter(held_on__gte=start.date(), held_on__lt=end.date())],
        "url": ctx.url(reverse("weekly:week", args=[t.slug]) + f"?w={w}"),
    }


def get_daily_papers(ctx, team, day=None, **_):
    t = ctx.team(team)
    if day:
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise ToolError("day must look like 2026-12-08") from None
    else:
        d = DailyItem.objects.filter(team=t).order_by("-feed_date").values_list("feed_date", flat=True).first()
        if d is None:
            return {"team": t.slug, "day": None, "papers": []}
    items = (DailyItem.objects.filter(team=t, feed_date=d).select_related("paper")
             .annotate(votes=Count("upvoted_by")).order_by("-votes", "-score"))
    return {"team": t.slug, "day": str(d), "papers": [
        {**_paper(ctx, it.paper), "why": it.reasons, "upvotes": it.votes} for it in items]}


def get_paper(ctx, arxiv_id, **_):
    from papers.sources import arxiv

    aid = arxiv.normalize_id(str(arxiv_id))
    p = Paper.objects.filter(arxiv_id=aid).first() if aid else None
    if p is None:
        raise ToolError("This paper is not on the site yet. Use save_paper to add it.")
    out = _paper(ctx, p, full=True)
    teams = Team.objects.filter(memberships__user=ctx.user)
    from ideas.models import Comment

    out["discussion"] = [{"by": _name(c.author), "team": c.team.slug, "body": c.body, "page": c.page,
                          "at": c.created_at.isoformat()}
                         for c in Comment.objects.filter(paper=p, team__in=teams).select_related("author", "team")[:50]]
    return out


def search_site_papers(ctx, query, limit=10, **_):
    q = str(query).strip()
    if not q:
        raise ToolError("Give a query")
    papers = Paper.objects.filter(Q(title__icontains=q) | Q(abstract__icontains=q) | Q(arxiv_id=q)).order_by("-published")
    return {"papers": [_paper(ctx, p) for p in papers[: max(1, min(int(limit), 30))]]}


def list_experiments(ctx, team, member=None, idea_id=None, limit=20, **_):
    t = ctx.team(team)
    qs = t.experiments.select_related("uploaded_by", "idea__team")
    if member:
        m = _member(t, member)
        qs = qs.filter(uploaded_by=m)
    if idea_id:
        qs = qs.filter(idea_id=idea_id)
    return {"experiments": [_exp(ctx, e) for e in qs[: max(1, min(int(limit), 100))]]}


def get_experiment(ctx, id, **_):
    e = Experiment.objects.filter(pk=id, team__memberships__user=ctx.user).select_related("uploaded_by", "idea__team").first()
    if e is None:
        raise ToolError("No such experiment in your teams")
    return _exp(ctx, e, full=True)


def _member(team, who):
    found = research._attendees(team, [who])
    if not found:
        raise ToolError(f"No member called {who} in this team")
    return found[0]


def get_research(ctx, team, member=None, **_):
    t = ctx.team(team)
    m = _member(t, member) if member else ctx.user
    r = research.research_for(t, m, ctx.user)
    return {
        "member": _name(m), "team": t.slug,
        "url": ctx.url(reverse("research:mine", args=[t.slug]) + ("" if m == ctx.user else f"?m={m.pk}")),
        "weekly_updates": [_update(u) for u in r["updates"]],
        "experiments": [_exp(ctx, e) for e in r["runs"]],
        "artifacts": [_artifact(ctx, a) for a in r["artifacts"]],
        "videos": [{"paper": v.paper.arxiv_id, "title": v.paper.title, "duration_s": round(v.duration_s),
                    "url": ctx.url(reverse("cards:card", args=[v.paper.arxiv_id]))} for v in r["videos"]],
        "meetings": [_meeting(ctx, n) for n in r["meetings"]],
    }


def list_meetings(ctx, team, limit=10, **_):
    t = ctx.team(team)
    notes = MeetingNote.visible_to(ctx.user, t).prefetch_related("attendees").select_related("author")
    return {"meetings": [_meeting(ctx, n) for n in notes[: max(1, min(int(limit), 50))]]}


def get_meeting(ctx, id, **_):
    teams = Team.objects.filter(memberships__user=ctx.user)
    n = (MeetingNote.objects.filter(pk=id, team__in=teams).filter(Q(status="published") | Q(author=ctx.user))
         .select_related("author").first())
    if n is None:
        raise ToolError("No such meeting notes, or they are someone else's draft")
    return _meeting(ctx, n, full=True)


def list_ideas(ctx, team, **_):
    t = ctx.team(team)
    return {"ideas": [{"id": i.pk, "title": i.title, "status": i.status, "hypothesis": i.hypothesis,
                       "by": _name(i.author), "papers": [p.arxiv_id for p in i.papers.all()],
                       "url": ctx.url(i.get_absolute_url())}
                      for i in t.ideas.select_related("author").prefetch_related("papers")]}


# ---- writing ------------------------------------------------------------------------------------------

def draft_weekly_update(ctx, team, week=None, experiments=None, **sections):
    t, w = ctx.team(team), _week(week)
    texts = {k: str(sections.get(k) or "")[:5000] for k, _ in SECTIONS}
    if not any(v.strip() for v in texts.values()):
        raise ToolError(f"Send at least one of {', '.join(k for k, _ in SECTIONS)}")
    upd, _ = WeeklyUpdate.objects.get_or_create(team=t, author=ctx.user, week=str(w))
    if upd.status == "published":
        raise ToolError("Your update for this week is already published. The member edits it on the site.")
    for k, v in texts.items():
        setattr(upd, k, v)
    upd.source = "agent"
    upd.save()
    if experiments:
        upd.experiments.set(Experiment.objects.filter(team=t, pk__in=[i for i in experiments if isinstance(i, int)]))
    return {"id": upd.pk, "week": str(w), "status": "draft",
            "review_and_publish_at": ctx.url(reverse("weekly:update", args=[t.slug]) + f"?w={w}")}


def report_experiment(ctx, team, run_key, name, **payload):
    t = ctx.team(team)
    try:
        exp, created = exp_service.upsert(t, ctx.user, {"run_key": run_key, "name": name, **payload})
    except exp_service.BadPayload as exc:
        raise ToolError(str(exc)) from None
    return {"id": exp.pk, "created": created, "url": ctx.url(exp.get_absolute_url())}


def upload_artifact(ctx, team, title, filename=None, content_base64=None, url=None, kind=None, description="",
                    week=None, experiment_id=None, **_):
    t = ctx.team(team)
    data = None
    if content_base64:
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ToolError("content_base64 is not valid base64") from None
        if not filename:
            raise ToolError("Give the filename with its extension, e.g. slides.pdf")
    try:
        art = research.save_artifact(t, ctx.user, title=title, kind=kind or "", filename=filename or "", data=data,
                                     url=url or "", description=description, week=week or "",
                                     experiment_id=experiment_id, source="agent")
    except research.Invalid as exc:
        raise ToolError(str(exc)) from None
    return {**_artifact(ctx, art), "page": ctx.url(reverse("research:mine", args=[t.slug]) + "?tab=artifacts")}


def draft_meeting_notes(ctx, team, title, held_on=None, notes="", decisions="", action_items="", attendees=None,
                        experiments=None, papers=None, meeting_id=None, **_):
    t = ctx.team(team)
    note = None
    if meeting_id:
        note = MeetingNote.objects.filter(pk=meeting_id, team=t, author=ctx.user).first()
        if note is None:
            raise ToolError("You can only change meeting notes you wrote")
        if note.status == "published":
            raise ToolError("These notes are published. The member edits them on the site.")
    fields = {"title": title, "held_on": held_on or str(timezone.localdate()), "notes": notes,
              "decisions": decisions, "action_items": action_items}
    for key, value in (("attendees", attendees), ("experiments", experiments), ("papers", papers)):
        if value is not None:
            fields[key] = value
    try:
        note = research.save_meeting(t, ctx.user, fields, note=note, source="agent")
    except research.Invalid as exc:
        raise ToolError(str(exc)) from None
    return {**_meeting(ctx, note), "status": "draft",
            "review_and_publish_at": ctx.url(reverse("research:meeting_edit", args=[t.slug, note.pk]))}


def comment(ctx, team, body, arxiv_id=None, idea_id=None, experiment_id=None, **_):
    from ideas.service import add_comment

    t = ctx.team(team)
    body = str(body or "").strip()
    if not body:
        raise ToolError("Write the comment")
    subjects = [x for x in (arxiv_id, idea_id, experiment_id) if x]
    if len(subjects) != 1:
        raise ToolError("Comment on exactly one of arxiv_id, idea_id or experiment_id")
    kw = {}
    if arxiv_id:
        kw["paper"] = Paper.objects.filter(arxiv_id=str(arxiv_id)).first()
    elif idea_id:
        kw["idea"] = Idea.objects.filter(team=t, pk=idea_id).first()
    else:
        kw["experiment"] = Experiment.objects.filter(team=t, pk=experiment_id).first()
    if not any(kw.values()):
        raise ToolError("Not found in this team")
    c = add_comment(t, ctx.user, body[:5000], **kw)
    return {"id": c.pk, "posted_as": _name(ctx.user)}


def save_paper(ctx, arxiv_id, **_):
    from ideas.service import paper_for
    from reading.models import QueueItem

    try:
        p = paper_for(str(arxiv_id))
    except Exception as exc:  # noqa: BLE001 - arXiv down or unknown id: tell the agent, not a 500
        raise ToolError(f"Could not fetch {arxiv_id} from arXiv: {exc}") from None
    if p is None:
        raise ToolError("Give an arXiv id like 2406.01234 or an arxiv.org link")
    QueueItem.objects.get_or_create(user=ctx.user, paper=p)
    return {**_paper(ctx, p), "card_status": p.card_status, "saved": True}


TOOLS = [
    Tool("whoami", "Who am I", "Your name, your teams (with their slugs, members and topics) and the current ISO week. "
         "Call this first.", {}, whoami),
    Tool("get_week", "This week in a team", "A team's week: published weekly updates (plus your own draft), who has "
         "not posted, runs updated that week, open ideas and meeting notes.", {"team": TEAM, "week": WEEK}, get_week,
         ("team",)),
    Tool("get_daily_papers", "Daily papers", "The team's daily paper picks for a day (default: the latest), with why "
         "each was picked and the team's upvotes.",
         {"team": TEAM, "day": {"type": "string", "description": "Date like 2026-12-08"}}, get_daily_papers, ("team",)),
    Tool("get_paper", "Read a paper's card", "A paper's card on the site: abstract, motivation, summary, analysis with "
         "page cites, and your teams' discussion of it.", {"arxiv_id": {"type": "string"}}, get_paper, ("arxiv_id",)),
    Tool("search_site_papers", "Search papers on the site", "Papers already on the site whose title or abstract "
         "matches.", {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 30}},
         search_site_papers, ("query",)),
    Tool("list_ideas", "List ideas", "The team's research ideas with their status and linked papers.", {"team": TEAM},
         list_ideas, ("team",)),
    Tool("list_experiments", "List experiments", "Runs uploaded to the team, newest first; filter by member or idea.",
         {"team": TEAM, "member": {"type": "string", "description": "Name or email"}, "idea_id": {"type": "integer"},
          "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, list_experiments, ("team",)),
    Tool("get_experiment", "Read an experiment", "One run: summary, config, final metrics, the last points of each "
         "curve and its files.", {"id": {"type": "integer"}}, get_experiment, ("id",)),
    Tool("get_research", "Someone's research", "Everything one member made in a team: weekly updates, experiments, "
         "slides and files, overview videos and meeting notes. Default: you.",
         {"team": TEAM, "member": {"type": "string", "description": "Name or email; default you"}}, get_research,
         ("team",)),
    Tool("list_meetings", "List meeting notes", "The team's meeting notes, newest first (published, plus your drafts).",
         {"team": TEAM, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, list_meetings, ("team",)),
    Tool("get_meeting", "Read meeting notes", "One meeting's discussion, decisions and action items.",
         {"id": {"type": "integer"}}, get_meeting, ("id",)),
    Tool("draft_weekly_update", "Draft my weekly update", "Save the member's weekly update as a DRAFT. Only the member "
         "publishes it, on the site; tell them the review link. Sections: done (what I did), results, next, blockers "
         "(need help with); one point per line.",
         {"team": TEAM, "week": WEEK, "done": {"type": "string"}, "results": {"type": "string"},
          "next": {"type": "string"}, "blockers": {"type": "string"},
          "experiments": {"type": "array", "items": {"type": "integer"}, "description": "Run ids to attach"}},
         draft_weekly_update, ("team",), writes=True),
    Tool("report_experiment", "Report an experiment run", "Upload a run's summary, metrics and curves. ONLY after you "
         "showed the member a preview and they said yes. Never start or change a run. The same run_key updates the "
         "same run.",
         {"team": TEAM, "run_key": {"type": "string", "description": "Stable id of the run on the member's machine"},
          "name": {"type": "string"}, "summary": {"type": "string"},
          "run_status": {"type": "string", "enum": ["running", "finished", "failed", "unknown"]},
          "metrics": {"type": "object", "description": "Final or best value per metric"},
          "curves": {"type": "object", "description": "Per metric, a list of [step, value]"},
          "config": {"type": "object"}, "idea_id": {"type": "integer"},
          "source": {"type": "string", "description": "Machine and folder it was read from"}},
         report_experiment, ("team", "run_key", "name"), writes=True),
    Tool("upload_artifact", "Add slides or a file", "Add slides, a figure, a notebook, data or a link to the member's "
         "research page in a team. Send a file as base64 (with its filename) or a url. Up to 25 MB.",
         {"team": TEAM, "title": {"type": "string"}, "filename": {"type": "string"},
          "content_base64": {"type": "string"}, "url": {"type": "string", "format": "uri"},
          "kind": {"type": "string", "enum": [k for k, _ in Artifact.KINDS]}, "description": {"type": "string"},
          "week": WEEK, "experiment_id": {"type": "integer"}},
         upload_artifact, ("team", "title"), writes=True),
    Tool("draft_meeting_notes", "Draft meeting notes", "Write up a team meeting as a DRAFT only the member sees until "
         "they publish it on the site. Pass meeting_id to revise a draft you made. One point per line; start action "
         "items with a name.",
         {"team": TEAM, "title": {"type": "string"}, "held_on": {"type": "string", "description": "Date like 2026-12-08"},
          "notes": {"type": "string"}, "decisions": {"type": "string"}, "action_items": {"type": "string"},
          "attendees": {"type": "array", "items": {"type": "string"}, "description": "Names or emails of members"},
          "experiments": {"type": "array", "items": {"type": "integer"}},
          "papers": {"type": "array", "items": {"type": "string"}, "description": "arXiv ids"},
          "meeting_id": {"type": "integer"}},
         draft_meeting_notes, ("team", "title"), writes=True),
    Tool("comment", "Comment in a discussion", "Post a comment under the member's name on a paper, an idea or a run. "
         "Only when the member asked you to post it.",
         {"team": TEAM, "body": {"type": "string"}, "arxiv_id": {"type": "string"}, "idea_id": {"type": "integer"},
          "experiment_id": {"type": "integer"}}, comment, ("team", "body"), writes=True),
    Tool("save_paper", "Save a paper", "Add an arXiv paper to the site and the member's reading list; its card is "
         "built in the background.", {"arxiv_id": {"type": "string", "description": "arXiv id or link"}}, save_paper,
         ("arxiv_id",), writes=True),
]
BY_NAME = {t.name: t for t in TOOLS}


def call(name: str, args: dict, user, base_url: str) -> dict:
    tool = BY_NAME.get(name)
    if tool is None:
        raise ToolError(f"No tool called {name}")
    if not isinstance(args, dict):
        raise ToolError("Arguments must be a JSON object")
    unknown = set(args) - set(tool.params)
    if unknown:
        raise ToolError(f"Unknown argument(s): {', '.join(sorted(unknown))}")
    missing = [r for r in tool.required if args.get(r) in (None, "")]
    if missing:
        raise ToolError(f"Missing: {', '.join(missing)}")
    return tool.handler(Ctx(user, base_url), **args)


