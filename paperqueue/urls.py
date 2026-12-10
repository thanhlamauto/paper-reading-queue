from django.contrib import admin
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import include, path, re_path

from paperqueue.media import media
from papers.views import explore
from teams.service import current_team


def home(request):
    team = current_team(request)
    if team:
        return redirect("weekly:week", slug=team.slug)
    if request.user.is_authenticated:
        return redirect("teams:new")
    return redirect("explore")


def favicon(request):
    """Browsers ask for /favicon.ico whatever the page says; send them the hashed icon once and for all."""
    from django.templatetags.static import static

    return redirect(static("favicon.svg"), permanent=True)


def healthz(request):
    return HttpResponse("ok")


urlpatterns = [
    path("", home, name="home"),
    path("healthz", healthz),
    path("favicon.ico", favicon),
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("me/", include("accounts.urls")),
    path("teams/", include("teams.urls")),
    path("t/<slug:slug>/", include("ideas.urls")),
    path("t/<slug:slug>/", include("weekly.urls")),
    path("t/<slug:slug>/", include("experiments.urls")),
    path("t/<slug:slug>/", include("daily.urls")),
    path("t/<slug:slug>/", include("research.urls")),
    path("api/v1/", include("experiments.api_urls")),
    path("", include("agent.urls")),
    path("explore/", explore, name="explore"),
    path("search/", include("papers.urls")),
    path("queue/", include("reading.urls")),
    path("papers/", include("cards.urls")),
    path("videos/", include("videos.urls")),
    path("feed/", include("feed.urls")),
    # Uploaded PDFs and rendered videos, with Range support so videos can seek. Fine for a class demo; a real deployment would use object storage.
    re_path(r"^media/(?P<path>.*)$", media),
]
