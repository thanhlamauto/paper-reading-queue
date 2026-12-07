from django.urls import path

from . import views

app_name = "weekly"
urlpatterns = [
    path("week/", views.this_week, name="week"),
]
