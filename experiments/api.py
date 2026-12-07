"""The Result Agent's API. Every call needs "Authorization: Bearer <key>", the key a member made on the
Connect your Claude page; the agent acts as that member and only reaches that member's teams."""

import json
import os

from django.core.files.base import ContentFile
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from teams.models import Team
from videos.models import AgentConnection

from . import service
from .models import Experiment, ExperimentFile

MAX_FILES = 20
MAX_FILE_BYTES = 10 * 1024 * 1024
ALLOWED = {".png": "figure", ".jpg": "figure", ".jpeg": "figure", ".gif": "figure", ".webp": "figure",
           ".pdf": "other", ".txt": "log", ".log": "log", ".csv": "other", ".json": "other", ".yaml": "other",
           ".yml": "other"}


def agent(view):
    def wrapped(request, *args, **kwargs):
        given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        conn = AgentConnection.objects.select_related("user").filter(key_hash=AgentConnection.hash(given)).first() if given else None
        if conn is None:
            return JsonResponse({"error": "Unknown key. Make one on the Connect your Claude page."}, status=401)
        AgentConnection.objects.filter(pk=conn.pk).update(last_seen_at=timezone.now())
        request.agent_user = conn.user
        return view(request, *args, **kwargs)
    return csrf_exempt(wrapped)


def _team(request, slug) -> Team:
    return get_object_or_404(Team, slug=slug, memberships__user=request.agent_user)


@agent
@require_GET
def me(request):
    teams = Team.objects.filter(memberships__user=request.agent_user).prefetch_related("ideas")
    return JsonResponse({
        "user": request.agent_user.email or request.agent_user.username,
        "teams": [{"slug": t.slug, "name": t.name,
                   "ideas": [{"id": i.pk, "title": i.title, "status": i.status} for i in t.ideas.exclude(status="dropped")]}
                  for t in teams],
    })


@agent
@require_POST
def push(request, slug):
    team = _team(request, slug)
    try:
        payload = json.loads(request.body or b"{}")
        exp, created = service.upsert(team, request.agent_user, payload)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Body is not JSON"}, status=400)
    except service.BadPayload as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"id": exp.pk, "created": created, "url": request.build_absolute_uri(exp.get_absolute_url())},
                        status=201 if created else 200)


@agent
@require_POST
def files(request, pk):
    exp = get_object_or_404(Experiment, pk=pk, uploaded_by=request.agent_user, team__memberships__user=request.agent_user)
    sent = request.FILES.getlist("files")
    if len(sent) + exp.files.count() > MAX_FILES:
        return JsonResponse({"error": f"At most {MAX_FILES} files per experiment"}, status=400)
    saved = []
    for f in sent:
        name = os.path.basename(f.name)[:200]
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOWED:
            return JsonResponse({"error": f"{name}: only {', '.join(sorted(ALLOWED))} files"}, status=400)
        if f.size > MAX_FILE_BYTES:
            return JsonResponse({"error": f"{name} is over 10 MB"}, status=400)
        old = exp.files.filter(name=name).first()
        if old:
            old.file.delete(save=False)
            old.delete()
        ef = ExperimentFile(experiment=exp, name=name, kind=ALLOWED[ext], caption=request.POST.get(f"caption:{name}", "")[:300])
        ef.file.save(f"{exp.pk}-{name}", ContentFile(f.read()), save=True)
        saved.append(name)
    return JsonResponse({"saved": saved})


def agent_script(request):
    """The uploader the skill calls; served so members can download it from the Connect page."""
    from django.conf import settings

    path = os.path.join(settings.BASE_DIR, "tools", "wrd_push.py")
    with open(path, "rb") as fh:
        resp = HttpResponse(fh.read(), content_type="text/x-python")
    resp["Content-Disposition"] = 'attachment; filename="wrd_push.py"'
    return resp


def skill_file(request):
    from django.conf import settings

    path = os.path.join(settings.BASE_DIR, "tools", "skills", "experiment-report", "SKILL.md")
    with open(path, "rb") as fh:
        resp = HttpResponse(fh.read(), content_type="text/markdown; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="SKILL.md"'
    return resp
