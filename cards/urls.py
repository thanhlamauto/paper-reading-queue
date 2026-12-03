from django.http import HttpResponse
from django.urls import path

app_name = "cards"
urlpatterns = [path("<str:arxiv_id>/", lambda r, arxiv_id: HttpResponse("card"), name="card")]
