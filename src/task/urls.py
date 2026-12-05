"""API routes. Trailing slashes are optional so both client styles work."""

from django.urls import re_path

from src.task import views

app_name = "task"

urlpatterns = [
    re_path(
        r"^locations/?$",
        views.LocationListView.as_view(),
        name="location-list",
    ),
    re_path(
        r"^locations/(?P<location_reference>[^/]+)/?$",
        views.LocationDetailView.as_view(),
        name="location-detail",
    ),
]
