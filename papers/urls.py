from django.http import HttpResponse
from django.urls import path

app_name = "papers"


def search_placeholder(request):
    return HttpResponse("search")


urlpatterns = [path("", search_placeholder, name="search")]
