from django.contrib import admin

from .models import QueueItem


@admin.register(QueueItem)
class QueueItemAdmin(admin.ModelAdmin):
    list_display = ("user", "paper", "status", "added_at")
    list_filter = ("status",)
