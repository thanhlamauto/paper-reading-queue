from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path


def home(request):
    if request.user.is_authenticated:
        return redirect("reading:list")
    return redirect("papers:search")


urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("accounts/", include("accounts.urls")),
    path("search/", include("papers.urls")),
    path("queue/", include("reading.urls")),
    path("papers/", include("cards.urls")),
    path("videos/", include("videos.urls")),
    path("feed/", include("feed.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
