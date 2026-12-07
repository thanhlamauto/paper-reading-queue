from django.urls import path

from . import agent_api, views

app_name = "videos"
urlpatterns = [
    path("paper/<str:arxiv_id>/", views.paper_videos, name="paper"),
    path("paper/<str:arxiv_id>/request/", views.request_video, name="request"),
    path("jobs/<int:pk>/status/", views.job_status, name="status"),
    path("jobs/<int:pk>/retry/", views.retry, name="retry"),
    path("connect/", views.connect_claude, name="connect"),
    path("agent/video_agent.py", views.agent_script, name="agent_script"),
    path("agent/claim/", agent_api.claim, name="agent_claim"),
    path("agent/jobs/<int:pk>/progress/", agent_api.progress, name="agent_progress"),
    path("agent/jobs/<int:pk>/result/", agent_api.result, name="agent_result"),
    path("agent/jobs/<int:pk>/fail/", agent_api.fail, name="agent_fail"),
]
