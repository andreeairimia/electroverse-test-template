"""Ingestion pipeline: ``integrated.json`` -> database rows.

Three steps, kept separate from the management command so they can be
called from tests or a shell:

1. ``load_locations`` reads and decodes the JSON document;
2. ``normalise_location`` maps one source document to our schema;
3. ``ingest`` inserts locations, EVSEs and connectors into the database.
"""

import json
import logging
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Mapping, TypedDict

from django.db import transaction
from django.utils.dateparse import parse_datetime

from src.task.models import EVSE, Connector, Country, Location, Operator

logger = logging.getLogger(__name__)


class IngestionError(ValueError):
    """Raised when a source document cannot be ingested."""


class ConnectorSchema(TypedDict):
    standard: str
    power: int


class EVSESchema(TypedDict):
    uid: str
    physical_identifier: str
    status: str
    connectors: list[ConnectorSchema]


class LocationSchema(TypedDict):
    external_id: str
    postal_code: str
    country_reference: str
    operator_reference: str
    latitude: float
    longitude: float
    last_updated: datetime | None
    evses: list[EVSESchema]


def _text(value: Any) -> str:
    """Trim and collapse internal whitespace in a string field."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _key(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _standard(value: Any) -> str:
    standard = _text(value)
    if not standard:
        raise IngestionError("Connector is missing a standard")
    return standard


def _status(value: Any) -> str:
    return _text(value) or "UNKNOWN"


def _country(value: Any) -> str:
    # Upper-cased so case variants cannot create duplicate Country rows.
    reference = _text(value).upper()
    if not reference:
        raise IngestionError(f"Missing country: {value!r}")
    return reference


def _power_kw(connector: Mapping[str, Any]) -> int:
    """Power in kW.

    Most connectors omit ``max_electric_power`` but carry a voltage and
    amperage, so derive watts from them: three-phase AC uses
    sqrt(3) * V * A, single-phase AC and DC use V * A.
    """
    try:
        watts = float(connector.get("max_electric_power") or 0)
        if not watts:
            voltage = float(connector.get("max_voltage") or 0)
            amperage = float(connector.get("max_amperage") or 0)
            watts = voltage * amperage
            if _key(connector.get("power_type")) == "AC3PHASE":
                watts *= math.sqrt(3)
    except (TypeError, ValueError) as exc:
        raise IngestionError("Invalid connector power values") from exc

    if watts < 0:
        raise IngestionError(f"Negative power value: {watts!r}")

    return round(watts / 1000)


def _last_updated(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    return parse_datetime(value.replace("Z", "+00:00"))


def _evse(evse: Mapping[str, Any]) -> EVSESchema:
    uid = _text(evse.get("uid"))
    if not uid:
        raise IngestionError("EVSE is missing a uid")

    connectors = []
    for connector in evse.get("connectors") or []:
        if not isinstance(connector, Mapping):
            raise IngestionError(f"Invalid connector on EVSE {uid}")
        connectors.append(
            ConnectorSchema(
                standard=_standard(connector.get("standard")),
                power=_power_kw(connector),
            )
        )

    return EVSESchema(
        uid=uid,
        physical_identifier=_text(evse.get("physical_reference")) or uid,
        status=_status(evse.get("status")),
        connectors=connectors,
    )


def normalise_location(item: Mapping[str, Any]) -> LocationSchema:
    """Map one source location onto our canonical shape."""
    external_id = _text(item.get("id"))
    if not external_id:
        raise IngestionError("Location is missing an id")

    coordinates = item.get("coordinates") or {}
    operator = item.get("operator") or {}
    operator_reference = _text(item.get("party_id"))
    if not operator_reference and isinstance(operator, Mapping):
        operator_reference = _text(operator.get("name"))

    evses: list[EVSESchema] = []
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

    return LocationSchema(
        external_id=external_id,
        postal_code=_text(item.get("postal_code")),
        country_reference=_country(item.get("country")),
        operator_reference=operator_reference or "UNKNOWN",
        latitude=float(coordinates.get("latitude")),
        longitude=float(coordinates.get("longitude")),
        last_updated=_last_updated(item.get("last_updated")),
        evses=evses,
    )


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


def ingest(path: str | Path):
    """Load, normalise and persist every location in a source file."""
    for item in load_locations(path):
        try:
            location_obj = normalise_location(item)
        except IngestionError as exc:
            logger.warning("Skipping invalid location: %s", exc)
            continue

        with transaction.atomic():
            operator, _ = Operator.objects.get_or_create(
                reference=location_obj["operator_reference"]
            )
            country, _ = Country.objects.get_or_create(
                reference=location_obj["country_reference"]
            )

            location, created = Location.objects.get_or_create(
                external_id=location_obj["external_id"],
                defaults={
                    "postal_code": location_obj["postal_code"],
                    "country": country,
                    "operator": operator,
                    "latitude": location_obj["latitude"],
                    "longitude": location_obj["longitude"],
                    "last_updated": location_obj["last_updated"],
                },
            )

            for evse_data in location_obj["evses"]:
                evse, evse_created = EVSE.objects.get_or_create(
                    location=location,
                    uid=evse_data["uid"],
                    defaults={
                        "physical_identifier": evse_data[
                            "physical_identifier"
                        ],
                        "status": evse_data["status"],
                    },
                )
                if evse_created:
                    Connector.objects.bulk_create(
                        Connector(
                            evse=evse, standard=c["standard"], power=c["power"]
                        )
                        for c in evse_data["connectors"]
                    )
