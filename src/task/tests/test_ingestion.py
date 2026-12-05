"""Tests for normalising, processing and persisting source data."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError

from src.task.ingestion import (
    IngestionError,
    ingest,
    load_locations,
    normalise_location,
)
from src.task.models import EVSE, Connector, Location
from src.task.tests.conftest import LOCATIONS

pytestmark = pytest.mark.django_db


def test_normalise_maps_and_cleans_fields():
    canonical = normalise_location(LOCATIONS[0])

    assert canonical["external_id"] == "13184"
    assert canonical["name"] == "Tesco Superstore - Ferndown"
    assert canonical["address"] == "Pennys Walk"
    assert canonical["country_reference"] == "GB"
    # party_id is the stable operator reference; operator is null here.
    assert canonical["operator_reference"] == "PP"
    assert canonical["latitude"] == Decimal("50.801130")
    assert canonical["longitude"] == Decimal("-1.893140")
    assert canonical["last_updated"] == datetime(
        2024, 2, 29, 8, 42, 2, tzinfo=timezone.utc
    )


def test_operator_name_is_used_when_party_id_is_missing():
    item = dict(LOCATIONS[1])
    item.pop("party_id")

    assert normalise_location(item)["operator_reference"] == "ACV Chargers"


def test_statuses_and_standards_are_normalised():
    first, second = normalise_location(LOCATIONS[0])["evses"]

    assert first["status"] == "AVAILABLE"
    assert second["status"] == "OCCUPIED"
    assert [c["standard"] for c in first["connectors"]] == ["TYPE2", "CCS"]
    assert normalise_location(LOCATIONS[1])["evses"][0]["status"] == (
        "OUT_OF_SERVICE"
    )


def test_power_is_converted_from_watts():
    connectors = normalise_location(LOCATIONS[0])["evses"][0]["connectors"]

    assert [c["power_kw"] for c in connectors] == [
        Decimal("7.00"),
        Decimal("22.00"),
    ]


def test_missing_power_is_derived_from_voltage_and_amperage():
    single_phase = normalise_location(LOCATIONS[0])["evses"][1]["connectors"][
        0
    ]
    direct_current = normalise_location(LOCATIONS[1])["evses"][0][
        "connectors"
    ][0]

    assert single_phase["power_kw"] == Decimal("7.36")  # 230 V * 32 A
    assert direct_current["power_kw"] == Decimal("50.00")  # 400 V * 125 A


def test_three_phase_power_uses_square_root_of_three():
    item = {
        "id": "three-phase",
        "name": "Three phase",
        "address": "A road",
        "city": "London",
        "postal_code": "N1",
        "country": "GBR",
        "party_id": "PP",
        "coordinates": {"latitude": 51.5, "longitude": -0.1},
        "evses": [
            {
                "uid": "E1",
                "physical_reference": "A",
                "status": "AVAILABLE",
                "connectors": [
                    {
                        "standard": "IEC_62196_T2",
                        "max_voltage": 400,
                        "max_amperage": 32,
                        "power_type": "AC_3_PHASE",
                    }
                ],
            }
        ],
    }

    power = normalise_location(item)["evses"][0]["connectors"][0]["power_kw"]

    assert power == Decimal("22.17")


def test_physical_reference_may_repeat_within_a_location():
    evses = normalise_location(LOCATIONS[0])["evses"]

    assert [evse["physical_identifier"] for evse in evses] == [
        "Arne-Robb",
        "Arne-Robb",
    ]
    assert len({evse["uid"] for evse in evses}) == 2


def test_invalid_location_raises():
    broken = dict(LOCATIONS[0])
    broken.pop("id")

    with pytest.raises(IngestionError, match="id"):
        normalise_location(broken)


def test_coordinates_are_validated():
    broken = dict(LOCATIONS[0])
    broken["coordinates"] = {"latitude": 120, "longitude": 0}

    with pytest.raises(IngestionError, match="out of range"):
        normalise_location(broken)


def test_ingest_persists_locations_evses_and_connectors(ingested, source_file):
    assert ingested.locations_created == 2
    assert ingested.locations_failed == 0
    assert ingested.evses == 3
    assert ingested.connectors == 4

    assert Location.objects.count() == 2
    assert EVSE.objects.count() == 3
    assert Connector.objects.count() == 4

    location = Location.objects.get(external_id="13184")
    assert location.postal_code == "BH22 9TH"
    assert location.country_reference == "GB"
    assert location.operator_reference == "PP"
    assert float(location.latitude) == pytest.approx(50.80113)
    assert location.evses.count() == 2

    evse = location.evses.get(uid="Arne-Robb-B")
    assert evse.physical_identifier == "Arne-Robb"
    assert evse.status == "OCCUPIED"
    assert evse.connectors.get().power_kw == Decimal("7.36")


def test_ingest_is_idempotent(ingested, source_file):
    second = ingest(source_file)

    assert second.locations_created == 0
    assert second.locations_updated == 2
    assert Location.objects.count() == 2
    assert EVSE.objects.count() == 3
    assert Connector.objects.count() == 4


def test_changed_source_updates_existing_rows(ingested, source_file):
    updated = json.loads(source_file.read_text())
    updated[0]["name"] = "Tesco - renamed"
    updated[0]["evses"][1]["status"] = "AVAILABLE"
    source_file.write_text(json.dumps(updated))

    stats = ingest(source_file)

    assert stats.locations_updated == 2
    assert Location.objects.get(external_id="13184").name == "Tesco - renamed"
    evse = EVSE.objects.get(uid="Arne-Robb-B")
    assert evse.status == "AVAILABLE"
    assert EVSE.objects.count() == 3


def test_removed_evses_and_connectors_are_deleted(ingested, source_file):
    updated = json.loads(source_file.read_text())
    updated[0]["evses"] = updated[0]["evses"][:1]
    updated[0]["evses"][0]["connectors"] = updated[0]["evses"][0][
        "connectors"
    ][:1]
    source_file.write_text(json.dumps(updated))

    ingest(source_file)

    assert EVSE.objects.filter(location__external_id="13184").count() == 1
    assert Connector.objects.count() == 2


def test_invalid_record_is_skipped_without_aborting_the_run(source_file):
    broken = json.loads(source_file.read_text())
    broken[1]["coordinates"] = None
    source_file.write_text(json.dumps(broken))

    stats = ingest(source_file)

    assert stats.locations_failed == 1
    assert stats.locations_created == 1
    assert stats.errors
    assert Location.objects.get(external_id="13184")


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(IngestionError, match="not found"):
        ingest(tmp_path / "missing.json")


def test_non_list_document_raises(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text('{"stations": []}')

    with pytest.raises(IngestionError, match="JSON array"):
        list(load_locations(path))


def test_load_data_command_reports_summary(source_file):
    call_command("load_data", file=str(source_file), verbosity=0)

    assert Location.objects.count() == 2


def test_load_data_command_errors_on_empty_source(tmp_path: Path):
    path = tmp_path / "empty.json"
    path.write_text("[]")

    with pytest.raises(CommandError, match="No locations"):
        call_command("load_data", file=str(path), verbosity=0)


def test_real_dataset_ingests_cleanly():
    stats = ingest(settings.DATA_FILE)

    assert stats.locations_failed == 0
    assert stats.locations_created == 52
    assert stats.evses == 106
    assert stats.connectors == 106
    assert Location.objects.get(external_id="13184").operator_reference == "PP"
    # Every connector gets a power reading, derived where the source omits it.
    assert not Connector.objects.filter(power_kw=0).exists()
