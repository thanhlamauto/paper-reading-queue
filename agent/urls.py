from django.urls import path

from . import views

app_name = "agent"
urlpatterns = [
    path("api/v1/tools", views.tool_list, name="tools"),
    path("api/v1/tools/<str:name>", views.tool_endpoint, name="tool"),
    path("api/v1/openapi.json", views.openapi, name="openapi"),
    path("llms.txt", views.llms_txt, name="llms"),
    path("mcp", views.mcp_endpoint, name="mcp"),
    path("mcp/k/<str:key>", views.mcp_endpoint, name="mcp_keyed"),
]
