from django.urls import path

from . import api

app_name = "api"
urlpatterns = [
    path("me", api.me, name="me"),
    path("teams/<slug:slug>/experiments", api.push, name="push"),
    path("experiments/<int:pk>/files", api.files, name="files"),
    path("teams/<slug:slug>/updates", api.update, name="update"),
    path("tools/wrd_push.py", api.agent_script, name="wrd_push"),
    path("tools/experiment-report/SKILL.md", api.skill_file, name="skill"),
]
