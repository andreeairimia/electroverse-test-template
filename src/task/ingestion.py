"""Ingestion pipeline: ``integrated.json`` -> database rows.

Three steps, kept separate from the management command so they can be
called from tests or a shell:

1. ``load_locations`` reads and decodes the JSON document;
2. ``normalise_location`` maps one source document onto our own shape,
   filling in what the source leaves out;
3. ``ingest`` upserts locations, EVSEs and connectors.
"""

import json
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator, Mapping, TypedDict

from django.db import transaction
from django.utils.dateparse import parse_datetime

from src.task.models import EVSE, Connector, Location

logger = logging.getLogger(__name__)

# Source connector vocabulary -> our own standard names. Keys are compared
# after stripping non-alphanumerics, so all separator styles match.
STANDARDS = {
    "IEC62196T2": "TYPE2",
    "IEC62196T2COMBO": "CCS",
    "CCS": "CCS",
    "CCS2": "CCS",
    "CHADEMO": "CHADEMO",
    "TESLAS": "TESLA",
    "TESLA": "TESLA",
}

STATUSES = {
    "AVAILABLE": "AVAILABLE",
    "OCCUPIED": "OCCUPIED",
    "CHARGING": "OCCUPIED",
    "INOPERATIVE": "OUT_OF_SERVICE",
    "OUTOFORDER": "OUT_OF_SERVICE",
    "OUTOFSERVICE": "OUT_OF_SERVICE",
    "UNAVAILABLE": "OUT_OF_SERVICE",
}

COUNTRIES = {
    "GB": "GB",
    "GBR": "GB",
    "UK": "GB",
    "UNITEDKINGDOM": "GB",
}


class IngestionError(ValueError):
    """Raised when a source document cannot be ingested."""


class CanonicalConnector(TypedDict):
    standard: str
    power_kw: Decimal


class CanonicalEVSE(TypedDict):
    uid: str
    physical_identifier: str
    status: str
    connectors: list[CanonicalConnector]


class CanonicalLocation(TypedDict):
    external_id: str
    name: str
    address: str
    city: str
    postal_code: str
    country_reference: str
    operator_reference: str
    latitude: Decimal
    longitude: Decimal
    last_updated: datetime | None
    evses: list[CanonicalEVSE]


@dataclass
class IngestStats:
    """What one run of ``ingest`` did."""

    locations_created: int = 0
    locations_updated: int = 0
    locations_failed: int = 0
    evses: int = 0
    connectors: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def locations_seen(self) -> int:
        return (
            self.locations_created
            + self.locations_updated
            + self.locations_failed
        )

    def summary(self) -> str:
        return (
            f"{self.locations_seen} locations "
            f"(created {self.locations_created}, "
            f"updated {self.locations_updated}, "
            f"failed {self.locations_failed}), "
            f"{self.evses} EVSEs, {self.connectors} connectors"
        )


def _text(value: Any) -> str:
    """Trim and collapse internal whitespace in a string field."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def load_locations(path: str | Path) -> Iterator[dict[str, Any]]:
    """Yield the location documents in a source file."""
    file_path = Path(path)
    if not file_path.is_file():
        raise IngestionError(f"Source file not found: {file_path}")
    try:
        document = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"Source file is not valid JSON: {file_path}"
        ) from exc
    if isinstance(document, dict):
        document = document.get("locations")
    if not isinstance(document, list):
        raise IngestionError("Source document must be a JSON array")
    for item in document:
        if not isinstance(item, Mapping):
            raise IngestionError("Each location must be a JSON object")
        yield dict(item)


def _decimal(value: Any, name: str, limit: int) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise IngestionError(f"Invalid {name}: {value!r}") from exc
    if not -limit <= number <= limit:
        raise IngestionError(f"{name} out of range: {value!r}")
    return number.quantize(Decimal("0.000001"))


def _standard(value: Any) -> str:
    key = re.sub(r"[^A-Z0-9]", "", str(value).upper())
    try:
        return STANDARDS[key]
    except KeyError:
        raise IngestionError(
            f"Unsupported connector standard: {value!r}"
        ) from None


def _status(value: Any) -> str:
    key = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    return STATUSES.get(key, "UNKNOWN")


def _country(value: Any) -> str:
    key = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    country = COUNTRIES.get(key, key[:2])
    if len(country) != 2 or not country.isalpha():
        raise IngestionError(f"Unsupported country: {value!r}")
    return country


def _power_kw(connector: Mapping[str, Any]) -> Decimal:
    """Power in kW.

    Most connectors omit ``max_electric_power`` but carry a voltage and
    amperage, so derive watts from them: three-phase AC uses
    sqrt(3) * V * A, single-phase AC and DC use V * A.
    """
    watts = connector.get("max_electric_power")
    if watts in (None, "", 0):
        voltage = Decimal(str(connector.get("max_voltage") or 0))
        amperage = Decimal(str(connector.get("max_amperage") or 0))
        watts = voltage * amperage
        if connector.get("power_type") == "AC_3_PHASE":
            watts *= Decimal(str(round(math.sqrt(3), 6)))
    try:
        power = Decimal(str(watts)) / 1000
    except (InvalidOperation, TypeError) as exc:
        raise IngestionError(f"Invalid power value: {watts!r}") from exc
    if power < 0:
        raise IngestionError(f"Negative power value: {watts!r}")
    return power.quantize(Decimal("0.01"))


def _last_updated(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    return parse_datetime(value.replace("Z", "+00:00"))


def _evse(evse: Mapping[str, Any]) -> CanonicalEVSE:
    uid = _text(evse.get("uid"))
    if not uid:
        raise IngestionError("EVSE is missing a uid")
    connectors = []
    for connector in evse.get("connectors") or []:
        if not isinstance(connector, Mapping):
            raise IngestionError(f"Invalid connector on EVSE {uid}")
        connectors.append(
            CanonicalConnector(
                standard=_standard(connector.get("standard")),
                power_kw=_power_kw(connector),
            )
        )
    return CanonicalEVSE(
        uid=uid,
        physical_identifier=_text(evse.get("physical_reference")) or uid,
        status=_status(evse.get("status")),
        connectors=connectors,
    )


def normalise_location(item: Mapping[str, Any]) -> CanonicalLocation:
    """Map one source location onto our canonical shape."""
    external_id = _text(item.get("id"))
    if not external_id:
        raise IngestionError("Location is missing an id")

    coordinates = item.get("coordinates") or {}
    operator = item.get("operator") or {}
    operator_reference = _text(item.get("party_id"))
    if isinstance(operator, Mapping):
        operator_reference = operator_reference or _text(operator.get("name"))

    evses: list[CanonicalEVSE] = []
    seen: set[str] = set()
    for raw_evse in item.get("evses") or []:
        if not isinstance(raw_evse, Mapping):
            raise IngestionError(f"Invalid EVSE on location {external_id}")
        evse = _evse(raw_evse)
        if evse["uid"] in seen:
            logger.warning(
                "Duplicate EVSE uid %s on location %s",
                evse["uid"],
                external_id,
            )
            continue
        seen.add(evse["uid"])
        evses.append(evse)

    return CanonicalLocation(
        external_id=external_id,
        name=_text(item.get("name")),
        address=_text(item.get("address")),
        city=_text(item.get("city")),
        postal_code=_text(item.get("postal_code")),
        country_reference=_country(item.get("country")),
        operator_reference=operator_reference or "UNKNOWN",
        latitude=_decimal(coordinates.get("latitude"), "latitude", limit=90),
        longitude=_decimal(
            coordinates.get("longitude"), "longitude", limit=180
        ),
        last_updated=_last_updated(item.get("last_updated")),
        evses=evses,
    )


def _upsert_children(
    location: Location, canonical: CanonicalLocation
) -> tuple[int, int]:
    """Write EVSEs and connectors, removing any that disappeared."""
    connector_count = 0
    for evse_data in canonical["evses"]:
        evse, _ = EVSE.objects.update_or_create(
            location=location,
            uid=evse_data["uid"],
            defaults={
                "physical_identifier": evse_data["physical_identifier"],
                "status": evse_data["status"],
            },
        )
        for position, connector_data in enumerate(evse_data["connectors"]):
            Connector.objects.update_or_create(
                evse=evse,
                position=position,
                defaults={
                    "standard": connector_data["standard"],
                    "power_kw": connector_data["power_kw"],
                },
            )
            connector_count += 1
        evse.connectors.exclude(
            position__lt=len(evse_data["connectors"])
        ).delete()

    location.evses.exclude(
        uid__in=[evse["uid"] for evse in canonical["evses"]]
    ).delete()
    return len(canonical["evses"]), connector_count


def ingest(path: str | Path) -> IngestStats:
    """Load, normalise and persist every location in a source file."""
    stats = IngestStats()
    for item in load_locations(path):
        try:
            canonical = normalise_location(item)
        except IngestionError as exc:
            stats.locations_failed += 1
            stats.errors.append(str(exc))
            logger.warning("Skipping invalid location: %s", exc)
            continue

        with transaction.atomic():
            location, created = Location.objects.update_or_create(
                external_id=canonical["external_id"],
                defaults={
                    "name": canonical["name"],
                    "address": canonical["address"],
                    "city": canonical["city"],
                    "postal_code": canonical["postal_code"],
                    "country_reference": canonical["country_reference"],
                    "operator_reference": canonical["operator_reference"],
                    "latitude": canonical["latitude"],
                    "longitude": canonical["longitude"],
                    "last_updated": canonical["last_updated"],
                },
            )
            evses, connectors = _upsert_children(location, canonical)

        stats.evses += evses
        stats.connectors += connectors
        if created:
            stats.locations_created += 1
        else:
            stats.locations_updated += 1

    return stats
