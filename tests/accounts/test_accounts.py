import pytest
from django.contrib.auth.models import User
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_signup_creates_profile(client):
    response = client.post(
        reverse("accounts:signup"),
        {"username": "lam", "password1": "a-strong-pass-123", "password2": "a-strong-pass-123"},
    )
    assert response.status_code == 302
    user = User.objects.get(username="lam")
    assert user.expertiseprofile.interests == []


def test_profile_saves_interests(client):
    user = User.objects.create_user("lam", password="x")
    client.force_login(user)
    response = client.post(
        reverse("accounts:profile"),
        {
            "form-TOTAL_FORMS": "3",
            "form-INITIAL_FORMS": "0",
            "form-0-field": "Computer Vision",
            "form-0-level": "expert",
            "form-1-field": "LLMs",
            "form-1-level": "beginner",
            "form-2-field": "",
            "form-2-level": "beginner",
        },
    )
    assert response.status_code == 302
    user.expertiseprofile.refresh_from_db()
    assert user.expertiseprofile.fields() == {"computer vision", "llms"}
    assert user.expertiseprofile.interests[0] == {"field": "Computer Vision", "level": "expert"}


def test_profile_requires_login(client):
    response = client.get(reverse("accounts:profile"))
    assert response.status_code == 302
    assert "/accounts/login/" in response["Location"]
