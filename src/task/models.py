"""Database models for charge point locations.

    Location -> EVSE -> Connector
"""

from django.db import models


class Operator(models.Model):
    """A charge point operator reference (source ``party_id``)."""

    reference = models.CharField(max_length=64, unique=True)

    def __str__(self) -> str:
        return self.reference


class Country(models.Model):
    """A country we have locations in."""

    reference = models.CharField(max_length=10, unique=True)

    class Meta:
        verbose_name_plural = "countries"

    def __str__(self) -> str:
        return self.reference


class Location(models.Model):
    """A charge point location, identified by the source ``id``."""

    external_id = models.CharField(max_length=100, unique=True)
    postal_code = models.CharField(max_length=20)
    operator = models.ForeignKey(
        Operator, on_delete=models.PROTECT, related_name="locations"
    )
    country = models.ForeignKey(
        Country, on_delete=models.PROTECT, related_name="locations"
    )
    latitude = models.FloatField()
    longitude = models.FloatField()
    last_updated = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["external_id"]

    def __str__(self) -> str:
        return self.external_id

    @property
    def coordinates(self) -> dict[str, float]:
        return {"lat": self.latitude, "lon": self.longitude}


class EVSE(models.Model):
    """One charge point at a location, holding one or more connectors."""

    location = models.ForeignKey(
        Location, on_delete=models.CASCADE, related_name="evses"
    )
    # Source unique ``uid``. ``physical_reference`` can be shared by several EVSEs.
    uid = models.CharField(max_length=100)
    physical_identifier = models.CharField(max_length=100)
    status = models.CharField(
        max_length=50, default="UNKNOWN"
    )  # source value, e.g. CHARGING

    class Meta:
        ordering = ["uid"]
        constraints = [
            models.UniqueConstraint(
                fields=["location", "uid"],
                name="uniq_evse_uid_per_location",
            )
        ]

    def __str__(self) -> str:
        return f"{self.location.external_id}/{self.uid}"


class Connector(models.Model):
    """A single plug on an EVSE."""

    evse = models.ForeignKey(
        EVSE, on_delete=models.CASCADE, related_name="connectors"
    )
    standard = models.CharField(
        max_length=50
    )  # source value, e.g. IEC_62196_T2
    power = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.standard} {self.power} kW"
