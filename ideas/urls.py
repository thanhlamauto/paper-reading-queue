from django.urls import path

from . import views

app_name = "ideas"
urlpatterns = [
    path("ideas/", views.idea_list, name="list"),
    path("ideas/new/", views.idea_new, name="new"),
    path("ideas/<int:pk>/", views.idea_detail, name="detail"),
    path("ideas/<int:pk>/status/", views.idea_status, name="status"),
    path("ideas/<int:pk>/papers/", views.idea_link, name="link"),
    path("ideas/<int:pk>/papers/<int:paper_pk>/remove/", views.idea_unlink, name="unlink"),
    path("ideas/<int:pk>/comment/", views.idea_comment, name="comment"),
    path("papers/<str:arxiv_id>/discussion/", views.paper_thread, name="paper_thread"),
    path("papers/<str:arxiv_id>/comment/", views.paper_comment, name="paper_comment"),
]
