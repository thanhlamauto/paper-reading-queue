from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from teams.service import member_team_or_404, use_team

from . import service
from .models import Artifact, MeetingNote

TABS = [("all", "Everything"), ("updates", "Weekly updates"), ("runs", "Experiments"), ("slides", "Slides"),
        ("artifacts", "Artifacts"), ("videos", "Videos"), ("meetings", "Meeting notes")]


@login_required
def research(request, slug):
    """Your research: everything one member made in this team, in one place."""
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    member = request.user
    if request.GET.get("m"):
        member = get_object_or_404(get_user_model(), pk=request.GET["m"], memberships__team=team)
    tab = request.GET.get("tab", "all")
    if tab not in dict(TABS):
        tab = "all"
    ctx = service.research_for(team, member, request.user)
    ctx.update({"team": team, "tab": tab, "tabs": TABS, "name": service.display_name(member),
                "teammates": [(u, service.display_name(u)) for u in service.members_of(team)]})
    return render(request, "research/research.html", ctx)


@login_required
def artifact_new(request, slug):
    team = member_team_or_404(request.user, slug)
    error = ""
    form = {"kind": request.GET.get("kind", ""), "week": str(_this_week())}
    if request.method == "POST":
        form = request.POST
        upload = request.FILES.get("file")
        try:
            service.save_artifact(
                team, request.user, title=form.get("title", ""), kind=form.get("kind", ""),
                filename=upload.name if upload else "", data=upload.read() if upload else None,
                url=form.get("url", "").strip(), description=form.get("description", ""), week=form.get("week", ""),
                experiment_id=form.get("experiment") or None)
        except service.Invalid as exc:
            error = str(exc)
        else:
            messages.success(request, "Added to your research.")
            return redirect(reverse("research:mine", args=[team.slug]) + "?tab=artifacts")
    return render(request, "research/artifact_form.html", {
        "team": team, "form": form, "error": error, "kinds": Artifact.KINDS,
        "runs": team.experiments.filter(uploaded_by=request.user)[:50],
        "max_mb": service.MAX_ARTIFACT_BYTES // (1024 * 1024), "extensions": sorted(service.EXTENSIONS)})


@login_required
@require_POST
def artifact_delete(request, slug, pk):
    team = member_team_or_404(request.user, slug)
    art = get_object_or_404(Artifact, pk=pk, team=team, owner=request.user)
    if art.file:
        art.file.delete(save=False)
    art.delete()
    messages.success(request, "Removed.")
    return redirect(reverse("research:mine", args=[team.slug]) + "?tab=artifacts")


@login_required
def meetings(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    notes = MeetingNote.visible_to(request.user, team).select_related("author").prefetch_related("attendees")
    return render(request, "research/meetings.html", {"team": team, "notes": notes})


@login_required
def meeting(request, slug, pk):
    team = member_team_or_404(request.user, slug)
    note = get_object_or_404(MeetingNote.visible_to(request.user, team), pk=pk)
    return render(request, "research/meeting.html", {"team": team, "note": note})


@login_required
def meeting_edit(request, slug, pk=None):
    team = member_team_or_404(request.user, slug)
    note = None
    if pk is not None:
        note = get_object_or_404(MeetingNote, pk=pk, team=team)
        if note.author != request.user:
            raise Http404
    error = ""
    members = service.members_of(team)
    if request.method == "POST":
        fields = {k: request.POST.get(k, "") for k in ("title", "held_on", "notes", "decisions", "action_items")}
        fields["attendees"] = request.POST.getlist("attendees")
        try:
            note = service.save_meeting(team, request.user, fields, note=note,
                                        publish=request.POST.get("action") == "publish")
        except service.Invalid as exc:
            error = str(exc)
        else:
            if note.status == "published":
                messages.success(request, "Published to the team.")
            else:
                messages.success(request, "Saved as a draft. Only you can see it until you publish it.")
            return redirect(note.get_absolute_url())
    attending = {u.pk for u in note.attendees.all()} if note else {request.user.pk}
    return render(request, "research/meeting_form.html", {
        "team": team, "note": note, "error": error, "today": timezone.localdate(),
        "members": [(u, service.display_name(u), u.pk in attending) for u in members],
        "post": request.POST if request.method == "POST" else None})


@login_required
@require_POST
def meeting_unpublish(request, slug, pk):
    team = member_team_or_404(request.user, slug)
    note = get_object_or_404(MeetingNote, pk=pk, team=team, author=request.user)
    note.status = "draft"
    note.save()
    messages.success(request, "Back to draft. Only you can see it now.")
    return redirect(note.get_absolute_url())


def _this_week():
    from weekly.weeks import Week

    return Week.current()
