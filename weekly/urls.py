from django.urls import path

from . import views

app_name = "weekly"
urlpatterns = [
    path("week/", views.this_week, name="week"),
    path("week/update/", views.update_edit, name="update"),
    path("week/slides/", views.slides, name="slides"),
]
