import pytest
from django.contrib.auth.models import User
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_signup_needs_a_verified_email_before_login(client, mailoutbox, settings):
    settings.ACCOUNT_EMAIL_VERIFICATION = "mandatory"
    response = client.post(
        reverse("account_signup"),
        {"email": "lam@example.com", "password1": "a-strong-pass-123", "password2": "a-strong-pass-123"},
    )
    assert response.status_code == 302
    user = User.objects.get(email="lam@example.com")
    assert user.expertiseprofile.interests == []
    # not logged in yet: a confirmation link was mailed
    assert "_auth_user_id" not in client.session
    assert len(mailoutbox) == 1
    link = next(w for w in mailoutbox[0].body.split() if "/accounts/confirm-email/" in w)
    response = client.get(link[link.index("/accounts/"):])
    assert response.status_code == 302
    assert client.session["_auth_user_id"] == str(user.pk)


def test_login_with_email(client):
    User.objects.create_user("lam", email="lam@example.com", password="a-strong-pass-123")
    from allauth.account.models import EmailAddress

    EmailAddress.objects.create(user=User.objects.get(), email="lam@example.com", verified=True, primary=True)
    response = client.post(reverse("account_login"), {"login": "lam@example.com", "password": "a-strong-pass-123"})
    assert response.status_code == 302
    assert "_auth_user_id" in client.session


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
