"""Read-only API used by the mobile app."""

from typing import Any

from django.db.models import Count, QuerySet
from django.http import Http404
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response

from src.task.models import Location
from src.task.serializers import (
    LocationDetailSerializer,
    LocationSummarySerializer,
)


class LocationListView(generics.GenericAPIView):
    """``GET /api/v1/locations`` - every location, summarised."""

    serializer_class = LocationSummarySerializer
    filterset_fields = {
        "country_reference": ["exact"],
        "operator_reference": ["exact"],
    }
    ordering_fields = ["external_id", "postal_code", "number_of_evses"]
    ordering = ["external_id"]

    def get_queryset(self) -> QuerySet[Location]:
        return Location.objects.annotate(number_of_evses=Count("evses"))

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response({"locations": serializer.data})


class LocationDetailView(generics.RetrieveAPIView):
    """``GET /api/v1/locations/<location_reference>`` - one location."""

    serializer_class = LocationDetailSerializer
    lookup_field = "external_id"
    lookup_url_kwarg = "location_reference"

    def get_queryset(self) -> QuerySet[Location]:
        return Location.objects.prefetch_related("evses__connectors")

    def get_object(self) -> Location:
        reference = self.kwargs[self.lookup_url_kwarg or self.lookup_field]
        location = self.get_queryset().filter(external_id=reference).first()
        if location is None:
            raise Http404("Location not found")
        return location
