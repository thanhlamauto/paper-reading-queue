from django.http import HttpResponse
from django.urls import path

app_name = "videos"
urlpatterns = [path("<str:arxiv_id>/", lambda r, arxiv_id: HttpResponse("video"), name="paper")]
