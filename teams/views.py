from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import service
from .forms import TeamForm
from .models import Invite, Membership


@login_required
def new(request):
    form = TeamForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        team = service.create_team(
            request.user, form.cleaned_data["name"], form.cleaned_data["description"], form.cleaned_data["topics"]
        )
        service.use_team(request, team)
        messages.success(request, f"Created {team.name}. Invite your teammates with a link below.")
        return redirect(team)
    return render(request, "teams/new.html", {"form": form})


@login_required
def detail(request, slug):
    team = service.member_team_or_404(request.user, slug)
    service.use_team(request, team)
    owner = team.role_of(request.user) == "owner"
    form = TeamForm(instance=team) if owner else None
    if owner and request.method == "POST":
        form = TeamForm(request.POST, instance=team)
        if form.is_valid():
            team = form.save(commit=False)
            team.topics = form.cleaned_data["topics"]
            team.save()
            messages.success(request, "Saved.")
            return redirect(team)
    invites = [i for i in team.invites.all() if i.usable()] if owner else []
    return render(request, "teams/detail.html", {
        "t": team,
        "owner": owner,
        "form": form,
        "members": team.memberships.select_related("user"),
        "invites": invites,
    })


@login_required
@require_POST
def switch(request, slug):
    team = service.member_team_or_404(request.user, slug)
    service.use_team(request, team)
    return redirect(request.POST.get("next") or "home")


@login_required
@require_POST
def invite(request, slug):
    team = service.member_team_or_404(request.user, slug)
    if team.role_of(request.user) != "owner":
        return HttpResponseForbidden("Only the team owner can make invite links")
    Invite.objects.create(team=team, created_by=request.user)
    return redirect(team)


@login_required
@require_POST
def revoke(request, slug, token):
    team = service.member_team_or_404(request.user, slug)
    if team.role_of(request.user) != "owner":
        return HttpResponseForbidden("Only the team owner can revoke invite links")
    Invite.objects.filter(team=team, token=token).update(revoked=True)
    return redirect(team)


@login_required
@require_POST
def remove(request, slug, user_id):
    team = service.member_team_or_404(request.user, slug)
    if team.role_of(request.user) != "owner" or user_id == request.user.pk:
        return HttpResponseForbidden("Only the owner can remove other members")
    Membership.objects.filter(team=team, user_id=user_id).delete()
    return redirect(team)


@login_required
@require_POST
def leave(request, slug):
    team = service.member_team_or_404(request.user, slug)
    m = Membership.objects.get(team=team, user=request.user)
    if m.role == "owner" and not team.memberships.filter(role="owner").exclude(pk=m.pk).exists():
        if team.memberships.count() > 1:
            messages.error(request, "Make another member an owner before you leave, or remove the others first.")
            return redirect(team)
        team.delete()
        messages.success(request, f"Deleted {team.name}: you were its last member.")
        return redirect("home")
    m.delete()
    return redirect("home")


@login_required
def join(request, token):
    invite = get_object_or_404(Invite, token=token)
    team = invite.team
    if team.role_of(request.user):
        service.use_team(request, team)
        return redirect(team)
    if not invite.usable():
        return render(request, "teams/join.html", {"invite": invite, "t": team, "expired": True}, status=410)
    if request.method == "POST":
        team, _ = service.accept(invite, request.user)
        service.use_team(request, team)
        messages.success(request, f"You joined {team.name}.")
        return redirect(team)
    return render(request, "teams/join.html", {"invite": invite, "t": team})
