from django.urls import path

from . import views

app_name = "reading"
urlpatterns = [
    path("", views.queue_list, name="list"),
    path("<int:pk>/status/", views.set_status, name="set_status"),
]
