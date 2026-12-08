from django.urls import path

from . import views

app_name = "cards"
urlpatterns = [
    path("<str:arxiv_id>/", views.card, name="card"),
    path("<str:arxiv_id>/results/", views.results, name="results"),
    path("<str:arxiv_id>/slides/", views.slides, name="slides"),
    path("<str:arxiv_id>/retry/", views.retry, name="retry"),
    path("<str:arxiv_id>/ask/", views.ask, name="ask"),
    path("<str:arxiv_id>/ask/<int:pk>/", views.question, name="question"),
    path("<str:arxiv_id>/related/", views.related, name="related"),
]
