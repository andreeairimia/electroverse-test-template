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

Other commands: `make test`, `make prep` (black, isort, mypy, lint), `make down`.

### Examples
- Rebuild and re-run the application in detached mode: `make up ARGS="--build --detach"`
- Running a specific test file: `make test ARGS="path/to/test.py"`
- Running tests matching a keyword: `make test ARGS="-k test_specific_test_case"`

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/locations` | All locations: coordinates, operator, country, postal code, EVSE count |
| `GET /api/v1/locations/<location_reference>` | One location with its EVSEs and connectors|

List query parameters:

- `country_reference`, `operator_reference`: exact filters (country is case-insensitive).
- `ordering`: `created_at`, `-created_at`, `updated_at`, `-updated_at`, or `distance`.
- `lat` and `lon`: required with `ordering=distance` (nearest first). Invalid input returns 400.

The admin (`/admin`) shows locations, operators and countries.

## Data model

`Operator` and `Country` each have many `Location`s. `Location` -> `EVSE` -> `Connector`.

- `location_reference` is the source location `id` (unique, string; UUIDs and integers mix).
- An EVSE is identified by its source `uid`. `physical_reference` is not unique, so it is only
  exposed as `physical_identifier`.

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

1. `load_data` ingests `integrated.json` first (`is_integrated=True`).
2. For each supplementing record, look for an unlinked integrated location:
   - within 10 m; if several, decide preference order e.g. the most similar address, then operator, then distance;
3. Match: copy `access_type` onto the integrated location and remember the `supplementing_id`.
   No match: store it as a new location with `is_integrated=False`, reference = `supplementing_id`, its own EVSEs and connectors.
4. Integrated locations that never match get `access_type=UNKNOWN`.
