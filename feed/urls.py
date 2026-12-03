from django.http import HttpResponse
from django.urls import path

app_name = "feed"
urlpatterns = [path("", lambda r: HttpResponse("feed"), name="today")]
