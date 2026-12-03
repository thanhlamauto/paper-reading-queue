from django.contrib import admin

from .models import Component, Metric, Paper, ResultTable


class ComponentInline(admin.TabularInline):
    model = Component
    extra = 0


@admin.register(Paper)
class PaperAdmin(admin.ModelAdmin):
    list_display = ("arxiv_id", "title", "card_status", "published")
    list_filter = ("card_status",)
    search_fields = ("arxiv_id", "title")
    inlines = [ComponentInline]


admin.site.register(ResultTable)
admin.site.register(Metric)
