# Octopus Electroverse - Charge Point API

## What is this project?
A Django + DRF service that ingests operator charge point data (`integrated.json`),
stores it in PostgreSQL and exposes it through a read-only REST API and the Django admin.

## Run it

```bash
make build
make up                                   # app on http://localhost:8000
make manage ARGS="migrate"
make manage ARGS="createsuperuser"        # for /admin
make manage ARGS="load_data"              # or: load_data --file path/to/file.json
```

`load_data` defaults to `octotest/settings.DATA_FILE` and accepts
`--file path/to/other.json`.

Other commands: `make test`, `make prep` (black, isort, mypy, lint), `make down`.

### Examples
- Rebuild and re-run the application in detached mode: `make up ARGS="--build --detach"`
- Running a specific test file: `make test ARGS="path/to/test.py"`
- Running tests matching a keyword: `make test ARGS="-k test_specific_test_case"`

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/locations` | All locations: coordinates, operator, country, postal code, EVSE count |
| `GET /api/v1/location/<location_reference>` | One location with its EVSEs and connectors|

List query parameters:

- `country_reference`, `operator_reference`: exact filters (country is case-insensitive).
- `ordering`: `created_at`, `-created_at`, `updated_at`, `-updated_at`, or `distance`.
- `lat` and `lon`: required with `ordering=distance` (nearest first). Invalid input returns 400.

The admin (`/admin`) shows locations, operators and countries.


## Data model

```mermaid
erDiagram
    Operator ||--o{ Location : "operates"
    Country  ||--o{ Location : "contains"
    Location ||--o{ EVSE : "has"
    EVSE     ||--o{ Connector : "has"
```

A location holds one or more EVSEs (charge points), and each EVSE holds one or more
connectors (plugs). Deleting a location removes its EVSEs and connectors (`CASCADE`).
An operator or country that still has locations cannot be deleted (`PROTECT`).


### Operator

| Field | Type | Notes |
|---|---|---|
| `reference` | `CharField(64)`, unique | Source `party_id`. Falls back to the operator name, then `UNKNOWN`. |

### Country

| Field | Type | Notes |
|---|---|---|
| `reference` | `CharField(10)`, unique | Upper-cased source value, e.g. `GBR`, `NLD`. |

### Location

| Field | Type | Notes |
|---|---|---|
| `reference` | `CharField(100)`, unique | Source location `id`. The API lookup key. |
| `postal_code` | `CharField(20)` | As supplied; may be an empty string. |
| `operator` | FK to Operator | `PROTECT`, `related_name="locations"` |
| `country` | FK to Country | `PROTECT`, `related_name="locations"` |
| `latitude`, `longitude` | `FloatField` | Degrees. Exposed as `coordinates: {lat, lon}`. |
| `last_updated` | `DateTimeField`, nullable | Source timestamp. |
| `created_at` | `DateTimeField` | Set on insert. |
| `updated_at` | `DateTimeField` | Set on every save. |

Default ordering is by `reference`.

### EVSE

| Field | Type | Notes |
|---|---|---|
| `location` | FK to Location | `CASCADE`, `related_name="evses"` |
| `uid` | `CharField(100)` | Source EVSE `uid`. |
| `physical_identifier` | `CharField(100)` | Source `physical_reference`, or the `uid` if absent. Several EVSEs can share one. |
| `status` | `CharField(50)`, default `UNKNOWN` | Source value, e.g. `AVAILABLE`, `CHARGING`. |

Unique on (`location`, `uid`). Default ordering is by `uid`.

### Connector

| Field | Type | Notes |
|---|---|---|
| `evse` | FK to EVSE | `CASCADE`, `related_name="connectors"` |
| `standard` | `CharField(50)` | Source value, e.g. `IEC_62196_T2`. |
| `power` | `PositiveIntegerField`, default 0 | Whole kW. |

Default ordering is by `id`. Connectors have no unique constraint and no source id.

### Design notes

- **Natural keys:** `reference` and `uid` hold the source ids, so loading the same file twice does not duplicate rows (`get_or_create`).
- **Power:** taken from `max_electric_power`, or derived from voltage x amperage (x sqrt(3) for three-phase AC), then rounded to whole kW. Missing values give 0.
- **Raw vocabularies:** `status` and `standard` are stored as received, so the API shows source values.
- **Derived fields:** `number_of_evses` is computed per request with `Count("evses")` and is not stored.
- **Indexes:** the unique constraints and foreign keys create indexes. Latitude and longitude are not indexed, so `ordering=distance` calculates the distance for every row. That is fine at this size and needs a spatial index later.

## Assumptions

- Operator is the source `party_id` (falls back to `operator.name`, then `UNKNOWN`).
- Country, connector standard and EVSE status are stored as the source gives them
  (for example `GBR`, `IEC_62196_T2`, `CHARGING`). No mapping tables.
- `power` is whole kW. When `max_electric_power` is missing it is derived from voltage x amperage
  (x sqrt(3) for three-phase AC) and rounded.
- Ingestion is insert-only. Existing rows are not updated or deleted, so a re-run is safe but
  source changes are ignored and `updated_at` equals `created_at`.
- A location that fails validation is skipped and logged. The rest of the run continues.
- Distance ordering uses plain SQL maths (no PostGIS).

## TODO

- Validate coordinates in ingestion (bad values currently fail instead of skipping the location).
- Give connectors an identity: an EVSE with several connectors only keeps the first.
- Updates and removals, ideally an upsert plus a soft-delete flag (`last_seen_at`).
- Return counts and errors from `ingest` and print them in `load_data`.
- Run ingestion on a schedule or queue, with `bulk_create` and a batch per operator.
- Move proximity to PostGIS with a spatial index if the dataset grows.
- Pagination on the list endpoint, and more data-quality checks and validation.
- More tests (edge cases, filters and ordering).

## Advanced: combining `supplementing.json`

A second file describes the same places with different identifiers, some corrected
values and a few new locations. It also carries `access_type`. The aim is to
merge it with the integrated data, show `access_type` on the detail view, and add an
`is_integrated` flag to both views (`true` only if the location exists in the
integrated file; unmatched supplementing locations are still shown).

**Proposed approach**
1. Treat the integrated file as the source of truth and load it first.
2. For each supplementing record, look among the unlinked integrated locations for candidates within 10 m, ranked by address similarity, operator match, then distance;
3. On a match, record the link and take `access_type`. Otherwise store the record as its own location with its own EVSEs and `is_integrated=false`.
4. Integrated locations that never match get `access_type=UNKNOWN`.
