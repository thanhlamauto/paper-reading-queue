"""Settings and limits that keep the public site safe."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.urls import reverse

ROOT = Path(__file__).resolve().parent.parent


def _settings_in_child(**env):
    clean = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "DEBUG", "DJANGO_SETTINGS_MODULE")}
    return subprocess.run([sys.executable, "-c", "import paperqueue.settings as s; print(s.DEBUG)"],
                          cwd=ROOT, env={**clean, **env}, capture_output=True, text=True, check=False)


def test_debug_is_off_and_a_missing_secret_key_stops_the_server():
    r = _settings_in_child()
    assert r.returncode != 0 and "SECRET_KEY is not set" in r.stderr


def test_a_laptop_with_debug_on_needs_no_secret_key():
    r = _settings_in_child(DEBUG="true")
    assert r.returncode == 0 and r.stdout.strip() == "True"


@pytest.mark.django_db
def test_weak_passwords_are_refused_at_signup(client):
    r = client.post(reverse("account_signup"), {"email": "lam@example.com", "password1": "12345678", "password2": "12345678"})
    assert r.status_code == 200
    assert not User.objects.exists()


@pytest.mark.django_db
def test_signups_from_one_address_are_rate_limited(client, settings):
    cache.clear()
    settings.ACCOUNT_RATE_LIMITS = {"signup": "2/h/ip"}
    codes = []
    for i in range(3):
        r = client.post(reverse("account_signup"), {
            "email": f"u{i}@example.com", "password1": "a-strong-pass-123", "password2": "a-strong-pass-123"})
        codes.append(r.status_code)
        client.logout()
    assert codes[-1] == 429
    assert User.objects.count() == 2
