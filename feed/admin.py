from django.contrib import admin

from .models import FeedPost, FeedSource


@admin.register(FeedSource)
class FeedSourceAdmin(admin.ModelAdmin):
    list_display = ("handle", "field", "active")
    list_filter = ("active", "field")
    list_editable = ("active",)


@admin.register(FeedPost)
class FeedPostAdmin(admin.ModelAdmin):
    list_display = ("source", "posted_at", "arxiv_id")
