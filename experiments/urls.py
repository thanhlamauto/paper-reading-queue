from django.urls import path

from . import views

app_name = "experiments"
urlpatterns = [
    path("experiments/", views.exp_list, name="list"),
    path("experiments/compare/", views.exp_compare, name="compare"),
    path("experiments/<int:pk>/", views.exp_detail, name="detail"),
    path("experiments/<int:pk>/comment/", views.exp_comment, name="comment"),
]
