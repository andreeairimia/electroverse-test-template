"""Read-only API used by the mobile app."""

from typing import Any

from django.db.models import Count, QuerySet
from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response

from src.task.filters import LocationFilter
from src.task.models import Location
from src.task.serializers import (
    LocationDetailSerializer,
    LocationSummarySerializer,
)


class LocationListView(generics.ListAPIView):
    """List every location, summarised.

    Query Parameters:
        `country_reference` - Filter by country code, matched case-insensitively (``nl`` equals ``NL``).
        `operator_reference` - Filter by perator reference, matched exactly and case-sensitively (``ACV``).
        `ordering` - Sort by ``created_at``, ``-created_at``, ``updated_at``, ``-updated_at`` or ``distance``.
        `lat`, `lon` - Origin for ``ordering=distance`` (latitude -90..90, longitude -180..180).
    """

    serializer_class = LocationSummarySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = LocationFilter

    def get_queryset(self) -> QuerySet[Location]:
        return Location.objects.select_related("operator", "country").annotate(
            number_of_evses=Count("evses")
        )

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        response = super().list(request, *args, **kwargs)
        response.data = {"locations": response.data}
        return response


class LocationDetailView(generics.RetrieveAPIView):
    """Return one location with its EVSEs and connectors.

    ``location_reference`` is the location's ``reference`` (the source id).
    """

    serializer_class = LocationDetailSerializer
    lookup_field = "reference"
    lookup_url_kwarg = "location_reference"

    def get_queryset(self) -> QuerySet[Location]:
        return Location.objects.select_related("operator", "country").prefetch_related(
            "evses__connectors"
        )
