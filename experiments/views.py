import json

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from ideas.views import _post, thread_ctx
from teams.service import member_team_or_404, use_team

from . import service
from .charts import line_chart
from .models import Experiment


def _team(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    return team


@login_required
def exp_list(request, slug):
    team = _team(request, slug)
    exps = team.experiments.select_related("idea__team", "uploaded_by")
    idea = request.GET.get("idea")
    who = request.GET.get("by")
    if idea and idea.isdigit():
        exps = exps.filter(idea_id=idea)
    if who and who.isdigit():
        exps = exps.filter(uploaded_by_id=who)
    return render(request, "experiments/list.html", {
        "exps": exps, "members": team.memberships.select_related("user"),
        "ideas": team.ideas.exclude(status="dropped"), "idea": idea, "who": who,
    })


@login_required
def exp_detail(request, slug, pk):
    team = _team(request, slug)
    exp = get_object_or_404(Experiment.objects.select_related("idea__team", "uploaded_by"), team=team, pk=pk)
    charts = [(name, line_chart([(exp.name, pts)])) for name, pts in sorted(exp.curves.items())]
    others = team.experiments.exclude(pk=exp.pk)
    if exp.idea_id:
        others = others.filter(idea_id=exp.idea_id)
    return render(request, "experiments/detail.html", {
        "exp": exp, "charts": [c for c in charts if c[1]], "figures": exp.files.filter(kind="figure"),
        "other_files": exp.files.exclude(kind="figure"), "others": others[:8],
        "config_text": json.dumps(exp.config, indent=2, ensure_ascii=False, default=str),
        **thread_ctx(team, experiment=exp),
    })


@login_required
def exp_compare(request, slug):
    team = _team(request, slug)
    ids = [int(i) for i in request.GET.getlist("run") if i.isdigit()][:8]
    exps = list(team.experiments.filter(pk__in=ids).select_related("uploaded_by"))
    exps.sort(key=lambda e: ids.index(e.pk))
    table = service.compare_table(exps) if exps else None
    charts = []
    if 2 <= len(exps) <= 3:  # overlay at most three runs; beyond that the table carries it
        names = sorted({k for e in exps for k in e.curves})
        for name in names:
            c = line_chart([(e.name, e.curves.get(name, [])) for e in exps])
            if c:
                charts.append((name, c))
    return render(request, "experiments/compare.html", {"exps": exps, "table": table, "charts": charts})


@login_required
@require_POST
def exp_comment(request, slug, pk):
    team = _team(request, slug)
    return _post(request, team, experiment=get_object_or_404(Experiment, team=team, pk=pk))
