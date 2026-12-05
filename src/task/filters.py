"""Query-string filtering and ordering for the locations list."""

import math

import django_filters
from django.db.models import F, FloatField, Value
from django.db.models.functions import ACos, Cos, Greatest, Least, Radians, Sin
from rest_framework.exceptions import ValidationError

from src.task.models import Location

EARTH_RADIUS_KM = 6371.0

ORDERING_CHOICES = [
    ("created_at", "Oldest added first"),
    ("-created_at", "Newest added first"),
    ("updated_at", "Least recently updated first"),
    ("-updated_at", "Most recently updated first"),
    ("distance", "Nearest first (needs lat and lon)"),
]


def distance_km(lat: float, lon: float):
    """Great-circle distance from (lat, lon), computed in the database."""
    lat_r, lon_r = math.radians(lat), math.radians(lon)
    cos_angle = Value(math.cos(lat_r)) * Cos(Radians(F("latitude"))) * Cos(
        Radians(F("longitude")) - Value(lon_r)
    ) + Value(math.sin(lat_r)) * Sin(Radians(F("latitude")))
    # Clamp: rounding can push the value just outside ACos's domain.
    clamped = Least(Value(1.0), Greatest(Value(-1.0), cos_angle))
    return EARTH_RADIUS_KM * ACos(clamped, output_field=FloatField())


class LocationFilter(django_filters.FilterSet):
    country_reference = django_filters.CharFilter(
        field_name="country__reference", lookup_expr="iexact"
    )
    operator_reference = django_filters.CharFilter(
        field_name="operator__reference", lookup_expr="exact"
    )
    lat = django_filters.NumberFilter(
        method="noop",
        min_value=-90,
        max_value=90,
        help_text="Latitude for ordering=distance.",
    )
    lon = django_filters.NumberFilter(
        method="noop",
        min_value=-180,
        max_value=180,
        help_text="Longitude for ordering=distance.",
    )
    ordering = django_filters.ChoiceFilter(
        choices=ORDERING_CHOICES, method="order", empty_label=None
    )

    class Meta:
        model = Location
        fields: list[str] = []

    def noop(self, queryset, name, value):
        """lat/lon only parameterise ordering; they do not filter."""
        return queryset

    def order(self, queryset, name, value):
        if value != "distance":
            return queryset.order_by(value, "external_id")
        lat = self.form.cleaned_data.get("lat")
        lon = self.form.cleaned_data.get("lon")
        if lat is None or lon is None:
            raise ValidationError(
                {"ordering": "ordering=distance requires both lat and lon."}
            )
        return queryset.annotate(
            distance=distance_km(float(lat), float(lon))
        ).order_by("distance", "external_id")
