"""Ingestion tests: processing and persistence."""

import json

import pytest

from src.task.ingestion import IngestionError, ingest
from src.task.models import EVSE, Connector, Location

pytestmark = pytest.mark.django_db


def connector(cid="c1", standard="IEC_62196_T2", **power):
    return {"id": cid, "standard": standard, **power}


def evse(uid="e1", physical="P1", status="AVAILABLE", connectors=None):
    return {
        "uid": uid,
        "physical_reference": physical,
        "status": status,
        "connectors": (
            connectors
            if connectors is not None
            else [connector(max_electric_power=7000)]
        ),
    }


def location(
    lid="L1",
    party="PP",
    country="GBR",
    postcode="AB1 2CD",
    evses=None,
    **extra
):
    return {
        "id": lid,
        "party_id": party,
        "country": country,
        "postal_code": postcode,
        "coordinates": {"latitude": "50.8", "longitude": "-1.9"},
        "last_updated": "2024-02-29T08:42:02Z",
        "evses": evses if evses is not None else [evse()],
        **extra,
    }


@pytest.fixture
def source(tmp_path):
    def write(*locations):
        path = tmp_path / "source.json"
        path.write_text(json.dumps(list(locations)))
        return path

    return write


def test_ingest_persists_location_evse_and_connector(source):
    ingest(source(location()))

    loc = Location.objects.get()
    assert (loc.external_id, loc.postal_code) == ("L1", "AB1 2CD")
    assert (loc.latitude, loc.longitude) == (50.8, -1.9)
    assert (loc.operator.reference, loc.country.reference) == ("PP", "GBR")

    unit = loc.evses.get()
    assert (unit.uid, unit.physical_identifier, unit.status) == (
        "e1",
        "P1",
        "AVAILABLE",
    )
    plug = unit.connectors.get()
    assert (plug.standard, plug.power) == ("IEC_62196_T2", 7)


@pytest.mark.parametrize(
    "fields, expected_kw",
    [
        ({"max_electric_power": 7000}, 7),
        (
            {
                "max_voltage": 230,
                "max_amperage": 16,
                "power_type": "AC_3_PHASE",
            },
            6,
        ),
        (
            {
                "max_voltage": 230,
                "max_amperage": 32,
                "power_type": "AC_1_PHASE",
            },
            7,
        ),
    ],
)
def test_power_is_stored_as_whole_kw(source, fields, expected_kw):
    ingest(source(location(evses=[evse(connectors=[connector(**fields)])])))

    assert Connector.objects.get().power == expected_kw


def test_ingest_is_idempotent_and_does_not_update(source):
    ingest(source(location(evses=[evse(status="AVAILABLE")])))
    ingest(
        source(location(postcode="ZZ9 9ZZ", evses=[evse(status="CHARGING")]))
    )

    assert (
        Location.objects.count(),
        EVSE.objects.count(),
        Connector.objects.count(),
    ) == (1, 1, 1)
    assert Location.objects.get().postal_code == "AB1 2CD"
    assert EVSE.objects.get().status == "AVAILABLE"


def test_invalid_location_is_skipped_without_aborting_the_run(source):
    ingest(source(location(lid=""), location("GOOD")))

    assert list(Location.objects.values_list("external_id", flat=True)) == [
        "GOOD"
    ]


def test_missing_file_raises(tmp_path):
    with pytest.raises(IngestionError):
        ingest(tmp_path / "nope.json")
