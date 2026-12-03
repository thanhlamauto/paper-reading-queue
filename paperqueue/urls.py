from django.conf import settings
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path, re_path
from django.views.static import serve

from papers.views import explore


def home(request):
    if request.user.is_authenticated:
        return redirect("reading:list")
    return redirect("explore")


urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("accounts/", include("accounts.urls")),
    path("explore/", explore, name="explore"),
    path("search/", include("papers.urls")),
    path("queue/", include("reading.urls")),
    path("papers/", include("cards.urls")),
    path("videos/", include("videos.urls")),
    path("feed/", include("feed.urls")),
    # Uploaded PDFs and rendered videos. Fine for a class demo; a real deployment would use object storage.
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
