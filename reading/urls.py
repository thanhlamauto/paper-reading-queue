from django.http import HttpResponse
from django.urls import path

app_name = "reading"
urlpatterns = [path("", lambda r: HttpResponse("queue"), name="list")]
