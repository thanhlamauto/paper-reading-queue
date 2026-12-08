from django.urls import path

from . import views

app_name = "daily"
urlpatterns = [
    path("daily/", views.daily, name="list"),
    path("daily/<int:pk>/upvote/", views.upvote, name="upvote"),
    path("daily/open/<str:arxiv_id>/", views.open_paper, name="open"),
]
