from .service import current_team as _current


def current_team(request):
    """The team the reader is working in, and their other teams, for the sidebar."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"team": None, "my_teams": []}
    team = _current(request)
    mine = [m.team for m in request.user.memberships.select_related("team")]
    return {"team": team, "my_teams": mine}
