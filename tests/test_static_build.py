"""The server serves static files with content-hashed names. A template that names a file that does not
exist would fail only there, so build the manifest here and render the main pages with it."""
import pytest
from django.contrib.auth.models import User
from django.core.management import call_command

from teams.service import create_team


@pytest.mark.django_db
def test_pages_render_with_hashed_static_files(client, settings, tmp_path):
    settings.STATIC_ROOT = tmp_path / "static"
    settings.STORAGES = {**settings.STORAGES,
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"}}
    call_command("collectstatic", interactive=False, verbosity=0)
    html = client.get("/explore/").content.decode()
    assert "/static/css/fonts." in html and "/static/js/htmx-2.0.4.min." in html
    assert "fonts.googleapis.com" not in html and "unpkg.com" not in html
    assert client.get("/accounts/login/").status_code == 200
    user = User.objects.create_user("lam", password="x")
    team = create_team(user, "Lab")
    client.force_login(user)
    for url in (f"/t/{team.slug}/week/", f"/t/{team.slug}/research/", f"/t/{team.slug}/meetings/", "/videos/connect/",
                f"/t/{team.slug}/week/slides/"):
        assert client.get(url).status_code == 200, url
    assert client.get("/favicon.ico").status_code == 301
