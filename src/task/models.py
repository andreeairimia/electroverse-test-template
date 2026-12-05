"""Database models for charge point locations.

    Location -> EVSE -> Connector

A ``Location`` is a street address, an ``EVSE`` is one charge point at
that address, and a ``Connector`` is a plug on that charge point.
"""

from decimal import Decimal

from django.db import models


class Location(models.Model):
    """A charge point location, identified by the upstream ``id``."""

    external_id = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    country_reference = models.CharField(max_length=2)
    operator_reference = models.CharField(max_length=20)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    last_updated = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["external_id"]
        indexes = [
            models.Index(fields=["country_reference", "operator_reference"]),
        ]

    def __str__(self) -> str:
        return f"{self.external_id} ({self.name})"

    @property
    def coordinates(self) -> dict[str, float]:
        return {
            "lat": float(self.latitude),
            "lon": float(self.longitude),
        }


class EVSE(models.Model):
    """One charge point at a location, holding one or more connectors."""

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE"
        OCCUPIED = "OCCUPIED"
        OUT_OF_SERVICE = "OUT_OF_SERVICE"
        UNKNOWN = "UNKNOWN"

    location = models.ForeignKey(
        Location, on_delete=models.CASCADE, related_name="evses"
    )
    #: Upstream ``uid``. This is the only identifier that is unique within
    #: a location; ``physical_reference`` can be shared by several EVSEs.
    uid = models.CharField(max_length=100)
    physical_identifier = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.UNKNOWN
    )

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

    class Standard(models.TextChoices):
        TYPE2 = "TYPE2"
        CCS = "CCS"
        CHADEMO = "CHADEMO"
        TESLA = "TESLA"

    evse = models.ForeignKey(
        EVSE, on_delete=models.CASCADE, related_name="connectors"
    )
    #: Zero-based index in the source document, used for stable upserts.
    position = models.PositiveSmallIntegerField()
    standard = models.CharField(max_length=20, choices=Standard.choices)
    power_kw = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal("0")
    )

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["evse", "position"],
                name="uniq_connector_position_per_evse",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_standard_display()} {self.power_kw} kW"
