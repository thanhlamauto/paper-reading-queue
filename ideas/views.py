from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from papers.models import Paper
from teams.service import member_team_or_404, use_team

from . import service
from .forms import CommentForm, IdeaForm
from .models import IDEA_STATUS, Comment, Idea


def _team(request, slug):
    team = member_team_or_404(request.user, slug)
    use_team(request, team)
    return team


@login_required
def idea_list(request, slug):
    team = _team(request, slug)
    status = request.GET.get("status", "")
    ideas = team.ideas.select_related("author").annotate(n_comments=Count("comments", distinct=True),
                                                         n_papers=Count("papers", distinct=True))
    counts = {s: 0 for s, _ in IDEA_STATUS}
    for row in team.ideas.values("status").annotate(n=Count("id")):
        counts[row["status"]] = row["n"]
    if status in counts:
        ideas = ideas.filter(status=status)
    return render(request, "ideas/list.html", {
        "ideas": ideas, "status": status, "tabs": [(s, label, counts[s]) for s, label in IDEA_STATUS],
        "total": sum(counts.values()),
    })


@login_required
def idea_new(request, slug):
    team = _team(request, slug)
    form = IdeaForm(request.POST or None, initial={"papers": request.GET.get("paper", "")})
    if request.method == "POST" and form.is_valid():
        idea = form.save(commit=False)
        idea.team, idea.author = team, request.user
        idea.save()
        missing = service.link_papers(idea, form.cleaned_data["papers"])
        if missing:
            messages.error(request, "Could not find on arXiv: " + ", ".join(missing))
        return redirect(idea)
    return render(request, "ideas/new.html", {"form": form})


@login_required
def idea_detail(request, slug, pk):
    team = _team(request, slug)
    idea = get_object_or_404(Idea.objects.select_related("author"), team=team, pk=pk)
    return render(request, "ideas/detail.html", {
        "idea": idea,
        "papers": idea.papers.all(),
        "experiments": idea.experiments.select_related("uploaded_by")[:12],
        **thread_ctx(team, idea=idea),
    })


@login_required
@require_POST
def idea_status(request, slug, pk):
    team = _team(request, slug)
    idea = get_object_or_404(Idea, team=team, pk=pk)
    try:
        idea.move_to(request.POST.get("status", ""))
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    return redirect(idea)


@login_required
@require_POST
def idea_link(request, slug, pk):
    team = _team(request, slug)
    idea = get_object_or_404(Idea, team=team, pk=pk)
    missing = service.link_papers(idea, request.POST.get("papers", ""))
    if missing:
        messages.error(request, "Could not find on arXiv: " + ", ".join(missing))
    return redirect(idea)


@login_required
@require_POST
def idea_unlink(request, slug, pk, paper_pk):
    team = _team(request, slug)
    idea = get_object_or_404(Idea, team=team, pk=pk)
    idea.papers.remove(paper_pk)
    return redirect(idea)


def _post(request, team, *, idea=None, paper=None, experiment=None):
    form = CommentForm(request.POST)
    if form.is_valid():
        parent = None
        if form.cleaned_data["parent"]:
            parent = get_object_or_404(Comment, team=team, pk=form.cleaned_data["parent"])
        try:
            service.add_comment(team, request.user, form.cleaned_data["body"], idea=idea, paper=paper,
                                experiment=experiment, parent=parent, page=form.cleaned_data["page"],
                                quote=form.cleaned_data["quote"])
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc))
    if request.headers.get("HX-Request"):
        return render(request, "ideas/_thread.html", thread_ctx(team, idea=idea, paper=paper, experiment=experiment))
    return redirect(idea or experiment or reverse("cards:card", args=[paper.arxiv_id]))


def thread_ctx(team, *, idea=None, paper=None, experiment=None):
    if idea:
        post_url = reverse("ideas:comment", args=[team.slug, idea.pk])
    elif experiment:
        post_url = reverse("experiments:comment", args=[team.slug, experiment.pk])
    else:
        post_url = reverse("ideas:paper_comment", args=[team.slug, paper.arxiv_id])
    return {"comments": service.thread(team, idea=idea, paper=paper, experiment=experiment), "form": CommentForm(),
            "post_url": post_url,
            "paper": paper, "idea": idea, "t": team,
            "linked_ideas": paper.ideas.filter(team=team) if paper else None}


@login_required
@require_POST
def idea_comment(request, slug, pk):
    team = _team(request, slug)
    return _post(request, team, idea=get_object_or_404(Idea, team=team, pk=pk))


@login_required
@require_POST
def paper_comment(request, slug, arxiv_id):
    team = _team(request, slug)
    return _post(request, team, paper=get_object_or_404(Paper, arxiv_id=arxiv_id))


@login_required
def paper_thread(request, slug, arxiv_id):
    """The team's discussion of a paper, loaded into the paper page."""
    team = _team(request, slug)
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    return render(request, "ideas/_thread.html", thread_ctx(team, paper=paper))
