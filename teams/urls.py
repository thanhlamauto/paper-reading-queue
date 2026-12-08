from django.urls import path

from . import views

app_name = "teams"
urlpatterns = [
    path("new/", views.new, name="new"),
    path("join/<str:token>/", views.join, name="join"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/switch/", views.switch, name="switch"),
    path("<slug:slug>/invite/", views.invite, name="invite"),
    path("<slug:slug>/invite/<str:token>/revoke/", views.revoke, name="revoke"),
    path("<slug:slug>/members/<int:user_id>/remove/", views.remove, name="remove"),
    path("<slug:slug>/leave/", views.leave, name="leave"),
]
