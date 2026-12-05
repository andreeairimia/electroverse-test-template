"""API contract tests for the endpoints consumed by the mobile app."""

import json
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from src.task.ingestion import ingest
from src.task.models import Location
from src.task.tests.test_ingestion import connector, evse, location

pytestmark = pytest.mark.django_db

SOUTH = "BH22 9TH"  # near Bournemouth
NORTH = "G83 7AR"  # Argyll


def _loc(lid, party, country, postcode, lat, lon, evses):
    doc = location(lid, party, country, postcode, evses=evses)
    doc["coordinates"] = {"latitude": str(lat), "longitude": str(lon)}
    return doc


@pytest.fixture
def loaded(tmp_path):
    path = tmp_path / "api.json"
    path.write_text(
        json.dumps(
            [
                _loc(
                    "13184",
                    "PP",
                    "GBR",
                    SOUTH,
                    50.80113,
                    -1.89314,
                    [
                        evse("a", "Arne-Robb"),
                        evse("b", "Arne-Robb", status="CHARGING"),
                    ],
                ),
                _loc(
                    "uuid-1",
                    "ACV",
                    "GBR",
                    NORTH,
                    56.188826,
                    -4.781272,
                    [
                        evse(
                            "c",
                            "Joan-Doug",
                            connectors=[
                                connector(
                                    "x", "CHADEMO", max_electric_power=50000
                                )
                            ],
                        )
                    ],
                ),
                _loc("nl-1", "EVB", "NLD", "1234 AB", 52.37, 4.89, []),
            ]
        )
    )
    return ingest(path)


def postcodes(response):
    return [item["postal_code"] for item in response.json()["locations"]]


class TestLocationList:
    url = staticmethod(lambda: reverse("task:location-list"))

    def test_matches_contract(self, loaded, client):
        response = client.get(self.url())

        assert response.status_code == 200
        payload = response.json()
        assert list(payload) == ["locations"]
        assert len(payload["locations"]) == 3

        south = next(
            i for i in payload["locations"] if i["postal_code"] == SOUTH
        )
        assert set(south) == {
            "coordinates",
            "operator_reference",
            "country_reference",
            "postal_code",
            "number_of_evses",
        }
        assert south["coordinates"] == {"lat": 50.80113, "lon": -1.89314}
        assert (south["operator_reference"], south["country_reference"]) == (
            "PP",
            "GBR",
        )
        assert south["number_of_evses"] == 2

    def test_location_without_evses_has_zero_count(self, loaded, client):
        items = client.get(self.url()).json()["locations"]

        assert (
            next(i for i in items if i["postal_code"] == "1234 AB")[
                "number_of_evses"
            ]
            == 0
        )

    def test_filter_by_country_is_case_insensitive(self, loaded, client):
        assert postcodes(
            client.get(self.url(), {"country_reference": "nld"})
        ) == ["1234 AB"]

    def test_filter_by_operator(self, loaded, client):
        assert postcodes(
            client.get(self.url(), {"operator_reference": "ACV"})
        ) == [NORTH]

    def test_filters_combine(self, loaded, client):
        response = client.get(
            self.url(),
            {"country_reference": "GBR", "operator_reference": "PP"},
        )

        assert postcodes(response) == [SOUTH]

    def test_filter_without_matches_returns_empty_list(self, loaded, client):
        response = client.get(self.url(), {"country_reference": "FRA"})

        assert response.json() == {"locations": []}

    def test_order_by_distance_nearest_first(self, loaded, client):
        south = client.get(
            self.url(), {"ordering": "distance", "lat": 50.8, "lon": -1.9}
        )
        north = client.get(
            self.url(), {"ordering": "distance", "lat": 56.2, "lon": -4.8}
        )

        assert postcodes(south)[0] == SOUTH
        assert postcodes(north)[0] == NORTH

    def test_distance_ordering_requires_both_coordinates(self, loaded, client):
        assert (
            client.get(self.url(), {"ordering": "distance"}).status_code == 400
        )
        assert (
            client.get(
                self.url(), {"ordering": "distance", "lat": 50}
            ).status_code
            == 400
        )

    @pytest.mark.parametrize(
        "params",
        [{"ordering": "name"}, {"ordering": "distance", "lat": 95, "lon": 0}],
    )
    def test_invalid_query_is_rejected(self, loaded, client, params):
        assert client.get(self.url(), params).status_code == 400

    def test_order_by_created_and_updated(self, loaded, client):
        old = timezone.now() - timedelta(days=30)
        Location.objects.filter(postal_code=NORTH).update(
            created_at=old, updated_at=old
        )

        assert (
            postcodes(client.get(self.url(), {"ordering": "created_at"}))[0]
            == NORTH
        )
        assert (
            postcodes(client.get(self.url(), {"ordering": "-created_at"}))[-1]
            == NORTH
        )
        assert (
            postcodes(client.get(self.url(), {"ordering": "-updated_at"}))[-1]
            == NORTH
        )


class TestLocationDetail:
    @staticmethod
    def url(ref):
        return reverse(
            "task:location-detail", kwargs={"location_reference": ref}
        )

    def test_matches_contract(self, loaded, client):
        response = client.get(self.url("13184"))

        assert response.status_code == 200
        body = response.json()
        assert set(body) == {
            "coordinates",
            "operator_reference",
            "country_reference",
            "postal_code",
            "evses",
        }
        assert body["postal_code"] == SOUTH
        assert {e["physical_identifier"] for e in body["evses"]} == {
            "Arne-Robb"
        }
        assert sorted(e["status"] for e in body["evses"]) == [
            "AVAILABLE",
            "CHARGING",
        ]
        assert set(body["evses"][0]) == {
            "physical_identifier",
            "status",
            "connectors",
        }
        assert body["evses"][0]["connectors"] == [
            {"power": 7, "standard": "IEC_62196_T2"}
        ]

    def test_uuid_reference_is_supported(self, loaded, client):
        body = client.get(self.url("uuid-1")).json()

        assert body["evses"][0]["connectors"] == [
            {"power": 50, "standard": "CHADEMO"}
        ]

    def test_unknown_reference_returns_404(self, loaded, client):
        assert client.get(self.url("missing")).status_code == 404

    def test_trailing_slash_is_accepted(self, loaded, client):
        assert client.get("/api/v1/locations/13184/").status_code == 200
