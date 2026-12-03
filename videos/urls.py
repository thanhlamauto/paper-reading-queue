from django.urls import path

from . import views

app_name = "videos"
urlpatterns = [
    path("paper/<str:arxiv_id>/", views.paper_videos, name="paper"),
    path("paper/<str:arxiv_id>/request/", views.request_video, name="request"),
    path("jobs/<int:pk>/status/", views.job_status, name="status"),
    path("jobs/<int:pk>/retry/", views.retry, name="retry"),
]
