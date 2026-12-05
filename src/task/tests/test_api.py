"""API contract tests for the endpoints consumed by the mobile app."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_location_list_matches_contract(ingested, client):
    response = client.get(reverse("task:location-list"))

    assert response.status_code == 200
    payload = response.json()
    assert list(payload) == ["locations"]
    assert len(payload["locations"]) == 2

    by_postcode = {item["postal_code"]: item for item in payload["locations"]}
    tesco = by_postcode["BH22 9TH"]
    assert set(tesco) == {
        "coordinates",
        "operator_reference",
        "country_reference",
        "postal_code",
        "number_of_evses",
    }
    assert tesco["coordinates"] == {"lat": 50.80113, "lon": -1.89314}
    assert tesco["operator_reference"] == "PP"
    assert tesco["country_reference"] == "GB"
    assert tesco["number_of_evses"] == 2
    assert by_postcode["G83 7AR"]["number_of_evses"] == 1


def test_location_list_filters(ingested, client):
    response = client.get(
        reverse("task:location-list"), {"operator_reference": "ACV"}
    )

    locations = response.json()["locations"]
    assert [item["postal_code"] for item in locations] == ["G83 7AR"]

    response = client.get(
        reverse("task:location-list"), {"country_reference": "FR"}
    )
    assert response.json()["locations"] == []


def test_location_detail_matches_contract(ingested, client):
    response = client.get(
        reverse(
            "task:location-detail",
            kwargs={"location_reference": "13184"},
        )
    )

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "coordinates",
        "operator_reference",
        "country_reference",
        "postal_code",
        "evses",
    }
    assert payload["coordinates"] == {"lat": 50.80113, "lon": -1.89314}

    evses = payload["evses"]
    assert [evse["physical_identifier"] for evse in evses] == [
        "Arne-Robb",
        "Arne-Robb",
    ]
    assert set(evses[0]) == {"physical_identifier", "status", "connectors"}
    assert evses[0]["status"] == "AVAILABLE"
    assert evses[0]["connectors"] == [
        {"power": 7, "standard": "TYPE2"},
        {"power": 22, "standard": "CCS"},
    ]
    assert evses[1]["status"] == "OCCUPIED"


def test_location_detail_reports_dc_power(ingested, client):
    response = client.get(
        reverse(
            "task:location-detail",
            kwargs={
                "location_reference": "05477c85-6d26-5291-be6f-086abb487cc2"
            },
        )
    )

    evse = response.json()["evses"][0]
    assert evse["status"] == "OUT_OF_SERVICE"
    assert evse["connectors"] == [
        {"power": 50, "standard": "CHADEMO"},
    ]


def test_location_detail_returns_404_for_unknown_reference(ingested, client):
    response = client.get(
        reverse(
            "task:location-detail",
            kwargs={"location_reference": "does-not-exist"},
        )
    )

    assert response.status_code == 404


def test_trailing_slash_is_supported(ingested, client):
    response = client.get("/api/v1/locations/")

    assert response.status_code == 200
    assert len(response.json()["locations"]) == 2
