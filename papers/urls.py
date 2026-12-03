from django.urls import path

from . import views

app_name = "papers"
urlpatterns = [
    path("", views.search, name="search"),
    path("import/", views.import_paper, name="import"),
]
