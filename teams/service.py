from django.db import transaction
from django.http import Http404

from .models import Invite, Membership, Team

SESSION_KEY = "team_id"


def current_team(request) -> Team | None:
    """The team picked in this session, else the reader's first team, else None."""
    user = request.user
    if not user.is_authenticated:
        return None
    if getattr(request, "_team", None) is not None:  # the view already loaded it (use_team)
        return request._team
    teams = Team.objects.filter(memberships__user=user)
    tid = request.session.get(SESSION_KEY)
    team = teams.filter(pk=tid).first() if tid else None
    return team or teams.order_by("memberships__joined_at").first()


def use_team(request, team: Team) -> None:
    if request.session.get(SESSION_KEY) != team.pk:
        request.session[SESSION_KEY] = team.pk
    request._team = team


def member_team_or_404(user, slug: str) -> Team:
    team = Team.objects.filter(slug=slug, memberships__user=user).first()
    if team is None:
        raise Http404("No such team, or you are not a member")
    return team


@transaction.atomic
def create_team(user, name: str, description: str = "", topics=None) -> Team:
    team = Team.objects.create(name=name, description=description, topics=topics or [], created_by=user)
    Membership.objects.create(team=team, user=user, role="owner")
    return team


@transaction.atomic
def accept(invite: Invite, user) -> tuple[Team, bool]:
    """Add user to the invite's team. Returns (team, joined_now)."""
    invite = Invite.objects.select_for_update().get(pk=invite.pk)
    _, created = Membership.objects.get_or_create(team=invite.team, user=user, defaults={"role": "member"})
    if created:
        invite.uses += 1
        invite.save(update_fields=["uses"])
    return invite.team, created
