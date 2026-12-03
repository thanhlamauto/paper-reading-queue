from django.contrib import admin

from . import service
from .models import Video, VideoJob


@admin.register(VideoJob)
class VideoJobAdmin(admin.ModelAdmin):
    list_display = ("paper", "mode", "state", "attempts", "updated_at", "error")
    list_filter = ("state", "mode")
    search_fields = ("paper__arxiv_id", "paper__title")
    readonly_fields = ("created_at", "updated_at")
    actions = ["retry_jobs"]

    @admin.action(description="Retry selected failed jobs")
    def retry_jobs(self, request, queryset):
        failed = list(queryset.filter(state="failed"))
        for job in failed:
            service.retry(job)
        self.message_user(request, f"Re-queued {len(failed)} job(s).")


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("paper", "mode", "duration_s", "created_at")
    list_filter = ("mode",)
