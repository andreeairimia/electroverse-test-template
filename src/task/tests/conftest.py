"""Shared fixtures for the task test suite.

The sample mirrors the real ``integrated.json``: string coordinates, a
null operator, an EVSE without ``max_electric_power``, and two EVSEs
sharing one ``physical_reference``.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from src.task.ingestion import ingest

LOCATIONS: list[dict[str, Any]] = [
    {
        "id": "13184",
        "name": "Tesco Superstore - Ferndown",
        "address": "Pennys Walk   ",
        "city": "Ferndown",
        "postal_code": "BH22 9TH",
        "country": "GBR",
        "party_id": "PP",
        "operator": None,
        "coordinates": {"latitude": "50.8011300", "longitude": "-1.8931400"},
        "last_updated": "2024-02-29T08:42:02Z",
        "evses": [
            {
                "uid": "Arne-Robb-A",
                "physical_reference": "Arne-Robb",
                "status": "AVAILABLE",
                "connectors": [
                    {
                        "id": "1",
                        "standard": "IEC_62196_T2",
                        "max_electric_power": 7000,
                    },
                    {
                        "id": "2",
                        "standard": "IEC_62196_T2_COMBO",
                        "max_electric_power": 22000,
                    },
                ],
            },
            {
                "uid": "Arne-Robb-B",
                "physical_reference": "Arne-Robb",
                "status": "CHARGING",
                "connectors": [
                    {
                        "id": "3",
                        "standard": "IEC_62196_T2",
                        "max_voltage": 230,
                        "max_amperage": 32,
                        "power_type": "AC_1_PHASE",
                    }
                ],
            },
        ],
    },
    {
        "id": "05477c85-6d26-5291-be6f-086abb487cc2",
        "name": "Forest Holidays - Ardgartan Argyll",
        "address": "Ardgartan Arrochar",
        "city": "Argyll and Bute",
        "postal_code": "G83 7AR",
        "country": "GB",
        "party_id": "ACV",
        "operator": {"name": "ACV Chargers"},
        "coordinates": {"latitude": "56.1888260", "longitude": "-4.7812720"},
        "last_updated": "2024-07-10T20:02:03Z",
        "evses": [
            {
                "uid": "Chet-Glen-B",
                "physical_reference": "Chet-Glen",
                "status": "OUTOFORDER",
                "connectors": [
                    {
                        "id": "1",
                        "standard": "CHADEMO",
                        "max_voltage": 400,
                        "max_amperage": 125,
                        "power_type": "DC",
                    }
                ],
            }
        ],
    },
]


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    path = tmp_path / "integrated.json"
    path.write_text(json.dumps(LOCATIONS), encoding="utf-8")
    return path


@pytest.fixture
def ingested(db: Any, source_file: Path) -> Any:
    return ingest(source_file)
