from django.urls import path

from . import views

app_name = "research"
urlpatterns = [
    path("research/", views.research, name="mine"),
    path("research/add/", views.artifact_new, name="artifact_new"),
    path("research/artifacts/<int:pk>/delete/", views.artifact_delete, name="artifact_delete"),
    path("meetings/", views.meetings, name="meetings"),
    path("meetings/new/", views.meeting_edit, name="meeting_new"),
    path("meetings/<int:pk>/", views.meeting, name="meeting"),
    path("meetings/<int:pk>/edit/", views.meeting_edit, name="meeting_edit"),
    path("meetings/<int:pk>/unpublish/", views.meeting_unpublish, name="meeting_unpublish"),
]
