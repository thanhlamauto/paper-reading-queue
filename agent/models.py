"""Short-lived keys that let the paper page's chat act as the member's own agent on the site."""

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from videos.models import AgentConnection

CHAT_KEY_LIFETIME = timedelta(minutes=15)


class ChatKey(models.Model):
    """Minted for one chat turn on a paper page and handed to Claude's MCP connector, so the member's Claude
    reaches this site's tools as that member. Only a hash is kept; it stops working after 15 minutes."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_keys")
    key_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField(db_index=True)

    @classmethod
    def mint(cls, user) -> str:
        cls.objects.filter(expires_at__lt=timezone.now()).delete()
        key = "wrdc_" + secrets.token_urlsafe(32)
        cls.objects.create(user=user, key_hash=AgentConnection.hash(key), expires_at=timezone.now() + CHAT_KEY_LIFETIME)
        return key

    @classmethod
    def user_for(cls, key: str):
        k = cls.objects.select_related("user").filter(key_hash=AgentConnection.hash(key), expires_at__gt=timezone.now()).first()
        return k.user if k else None
