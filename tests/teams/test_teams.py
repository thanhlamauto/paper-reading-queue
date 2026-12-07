from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from teams.models import Invite, Membership, Team

pytestmark = pytest.mark.django_db


@pytest.fixture
def lam(client):
    u = User.objects.create_user("lam", email="lam@example.com", password="x")
    client.force_login(u)
    return u


def make_team(owner, name="Vision Lab"):
    from teams.service import create_team

    return create_team(owner, name)


def test_create_team_makes_creator_owner(client, lam):
    r = client.post(reverse("teams:new"), {"name": "Vision Lab", "description": "", "topics": "cs.CV, diffusion"})
    team = Team.objects.get()
    assert r.status_code == 302 and r["Location"] == team.get_absolute_url()
    assert team.slug == "vision-lab"
    assert team.topics == ["cs.CV", "diffusion"]
    assert Membership.objects.get().role == "owner"


def test_slugs_stay_unique(lam):
    assert make_team(lam).slug == "vision-lab"
    assert make_team(lam).slug == "vision-lab-2"


def test_home_goes_to_team_or_to_create_one(client, lam):
    assert client.get("/")["Location"] == reverse("teams:new")
    team = make_team(lam)
    assert client.get("/")["Location"] == reverse("weekly:week", args=[team.slug])


def test_non_members_cannot_see_a_team(client, lam):
    other = User.objects.create_user("x", email="x@example.com")
    team = make_team(other)
    assert client.get(team.get_absolute_url()).status_code == 404


def test_invite_link_adds_member_once(client, lam):
    team = make_team(lam)
    client.post(reverse("teams:invite", args=[team.slug]))
    invite = Invite.objects.get()
    page = client.get(team.get_absolute_url()).content.decode()
    assert invite.get_absolute_url() in page

    bob = User.objects.create_user("bob", email="bob@example.com")
    client.force_login(bob)
    assert b"Join Vision Lab" in client.get(invite.get_absolute_url()).content
    r = client.post(invite.get_absolute_url())
    assert r["Location"] == team.get_absolute_url()
    assert team.role_of(bob) == "member"
    client.post(invite.get_absolute_url())
    invite.refresh_from_db()
    assert invite.uses == 1


def test_expired_or_revoked_invites_do_not_work(client, lam):
    team = make_team(lam)
    old = Invite.objects.create(team=team, expires_at=timezone.now() - timedelta(days=1))
    revoked = Invite.objects.create(team=team, revoked=True)
    bob = User.objects.create_user("bob", email="bob@example.com")
    client.force_login(bob)
    for i in (old, revoked):
        assert client.post(i.get_absolute_url()).status_code == 410
    assert team.role_of(bob) is None


def test_join_requires_login(client):
    owner = User.objects.create_user("o", email="o@example.com")
    invite = Invite.objects.create(team=make_team(owner))
    r = client.get(invite.get_absolute_url())
    assert r.status_code == 302 and "/accounts/login/" in r["Location"]


def test_only_owner_invites_and_removes(client, lam):
    owner = User.objects.create_user("o", email="o@example.com")
    team = make_team(owner)
    Membership.objects.create(team=team, user=lam)
    assert client.post(reverse("teams:invite", args=[team.slug])).status_code == 403
    assert client.post(reverse("teams:remove", args=[team.slug, owner.pk])).status_code == 403


def test_switch_team_changes_current_team(client, lam):
    a, b = make_team(lam, "A"), make_team(lam, "B")
    client.post(reverse("teams:switch", args=[b.slug]))
    assert client.get("/")["Location"] == reverse("weekly:week", args=[b.slug])
    client.post(reverse("teams:switch", args=[a.slug]))
    assert client.get("/")["Location"] == reverse("weekly:week", args=[a.slug])


def test_last_member_leaving_deletes_team(client, lam):
    team = make_team(lam)
    client.post(reverse("teams:leave", args=[team.slug]))
    assert not Team.objects.exists()
