# NASA FIRMS integration (Milestone 2.3)

Status: **implemented**. The adapter, PostgreSQL/PostGIS persistence, Huey task,
fire-proximity alerts and `/api/v1` read endpoints are present. The official
API pages were checked on **2026-12-16**; the API identified itself as version
**4.3.0**.

**Live-data status:** successful real retrievals were completed on
**2026-12-18** using an environment-configured free MAP_KEY. Global area
requests returned and parsed the following provider rows:

| Product | Acquisition date | Parsed detections |
| --- | --- | ---: |
| `MODIS_SP` | 2024-05-01 | 12,289 |
| `VIIRS_SNPP_SP` | 2024-05-01 | 67,023 |
| `VIIRS_NOAA20_SP` | 2024-05-01 | 62,640 |
| `VIIRS_NOAA21_SP` | 2024-05-01 | 60,797 |
| `LANDSAT_NRT` | 2024-05-01 | 2,023 |
| `MODIS_NRT` | 2026-12-16 | 6,613 |

These counts are live provider results, not fixtures. They verify retrieval
and parsing, not continuous coverage. Mocked provider tests and real
PostgreSQL/PostGIS integration tests remain explicitly labelled as such.

## 1. Service and credentials

The adapter calls the official area service:

```text
GET https://firms.modaps.eosdis.nasa.gov/api/area/csv/
    {MAP_KEY}/{SOURCE}/{AREA_COORDINATES}/{DAY_RANGE}[/{DATE}]
```

- `MAP_KEY`: free key from the
  [FIRMS MAP_KEY page](https://firms.modaps.eosdis.nasa.gov/api/map_key/),
  read only from `AGROSAT_FIRMS_MAP_KEY`. It is never hard-coded, returned by
  the API or written to provenance. Because the key is in the URL path, request
  URLs, cache keys, logs and errors replace it with `***`.
- `SOURCE`: one of the products in §2. Unknown products are rejected before an
  HTTP request or a database write.
- `AREA_COORDINATES`: `west,south,east,north` in EPSG:4326, or the provider's
  `world` extent. `FirmsBoundingBox.world()` represents that global extent;
  ingestion for a field uses a radius-derived box around its centroid.
- `DAY_RANGE`: **1–5 days**. Longer windows must be split by the caller; the
  current HTTP ingestion endpoint deliberately accepts at most five days.
- `DATE`: optional ISO `YYYY-MM-DD` start date. Without it, FIRMS returns its
  most recent data.
- Published quota: **5,000 transactions per MAP_KEY per 10-minute interval**.
  A large request can count as multiple transactions. The client defaults to
  0.2 requests/second, uses a one-hour filesystem cache and exponential backoff.

Official references: [API index](https://firms.modaps.eosdis.nasa.gov/api/) ·
[area service](https://firms.modaps.eosdis.nasa.gov/api/area/) ·
[fire footprints and latency](https://firms.modaps.eosdis.nasa.gov/api/kml_fire_footprints/) ·
[data availability](https://firms.modaps.eosdis.nasa.gov/api/data_availability/) ·
[missing data](https://firms.modaps.eosdis.nasa.gov/api/missing_data/).

## 2. Supported products are not interchangeable

`workers/ingestion/providers/firms_products.py` is the single product
catalogue. `VIIRS_SNPP_NRT` is the default; all nine documented area-service
sources are available.

| Source | Satellite / instrument | Native footprint | Product cadence | Coverage |
| --- | --- | ---: | --- | --- |
| `MODIS_SP`, `MODIS_NRT` | Terra + Aqua / MODIS | 1 km | SP daily; NRT orbit-driven, catalogue cadence 3-hourly | Global |
| `VIIRS_SNPP_SP`, `VIIRS_SNPP_NRT` | Suomi NPP / VIIRS | 375 m | SP daily; NRT orbit-driven, catalogue cadence 3-hourly | Global |
| `VIIRS_NOAA20_SP`, `VIIRS_NOAA20_NRT` | NOAA-20 / VIIRS | 375 m | SP daily; NRT orbit-driven, catalogue cadence 3-hourly | Global |
| `VIIRS_NOAA21_SP`, `VIIRS_NOAA21_NRT` | NOAA-21 / VIIRS | 375 m | SP daily; NRT orbit-driven, catalogue cadence 3-hourly | Global |
| `LANDSAT_NRT` | Landsat 8/9 / OLI + TIRS | 30 m | NRT; 16-day per-satellite revisit | **US and Canada only** |

Confidence remains product-specific. Live responses show numeric 0–100 values
for both MODIS SP and NRT; these remain uncategorised rather than being
silently recategorised as VIIRS confidence. VIIRS SP and NRT use `l` / `n` /
`h`, normalised to `low` / `nominal` / `high`. Landsat NRT uses `L` / `M` /
`H`; its medium category maps to AgroSat's `nominal` vocabulary. The raw
value is always kept in `confidence_raw`.

The CSV parser is header-driven. It accepts separate `acq_date` + `acq_time`
columns and a combined `acquisition_time`. Live `acq_time` values omit leading
zeroes, so the parser restores the four-character UTC `HHMM` width: `9` means
00:09 and `148` means 01:48. `bright_ti4` or `brightness` supplies the primary
brightness value. Unknown
columns such as `scan`, `track`, `instrument` and secondary brightness bands are
retained in `quality_flags`. Missing numeric fields remain SQL `NULL`, never
zero. Coordinates, timestamps and required headers are validated.

FIRMS removes RT/URT rows when corresponding NRT detections are processed or
when RT/URT data is older than six hours. Product freshness and the requested
window are recorded separately from acquisition and ingestion timestamps.

## 3. What a detection means

A detection is a **point representing a satellite pixel classified as fire**.
It is not a fire perimeter, burned area, or proof that a farm is burning.
Cloud, smoke, industrial heat, sensor characteristics and revisit gaps affect
interpretation. A nearby detection alone does not establish wind direction,
fire spread, crop damage or an agricultural recommendation; none of those is
computed here.

## 4. Persistence and spatial behaviour

Alembic revision `0003_milestone23_fires` adds:

- `fire_detections`: provider/dataset/product, satellite/instrument/collection,
  acquisition and ingestion timestamps, raw and normalised confidence,
  brightness, brightness uncertainty, FRP, native units, quality flags,
  provider-derived source id, complete redacted provenance, and both PostGIS
  `geometry(Point,4326)` and `geography(Point,4326)` forms.
- `fire_alerts`: field/farm ownership chain, nearest detection, distance and
  threshold in metres, confidence, age, count, active/expiry window,
  idempotency key and JSON evidence.
- `fire_alert_detections`: every triggering detection with distance and rank.

Both detection location forms have explicit GIST indexes. Nearby queries use
`ST_DWithin` on geography and `ST_Distance` in metres. `ST_Intersects` against
the actual field polygon makes an interior detection's distance exactly zero;
otherwise distance is measured to the field boundary. A coordinate is never
interpreted as a fire boundary.

The area service does not publish a stable row id. AgroSat therefore uses a
documented deterministic key:

```text
source_id = SHA256(satellite | acquired_at_utc | latitude:.5f | longitude:.5f)
idempotency_key = "FIRMS:" + product_code + ":" + source_id
```

The product-qualified key has a unique constraint. Re-ingestion and duplicate
rows within one payload are skipped. Coordinates rounded to five decimals are
used only for identity; stored coordinates retain their parsed values.

## 5. Ingestion and alerts

`POST /api/v1/ingestion/firms` creates an idempotent `firms_area` job and
enqueues `ingest_firms_area` only when a new job was created; a duplicate
request returns the existing job without repeating provider calls. A detection
missing brightness, FRP or provider confidence is stored with
`quality_flags.missing_fields`, makes the coverage window `gappy` and increments
the dataset's `missing_data` quality counter. The Huey
task retries transient failures three
times with exponential backoff and a timeout; credential, configuration and
response failures are recorded without useless retries. Every attempt and
failure is persisted. FIRMS uses independent configuration, cache, task and
provider-status records from
NASA POWER. The worker runs without Docker:

```powershell
.\.venv\Scripts\python.exe -m ingestion.main
# or process currently queued work and exit:
.\.venv\Scripts\python.exe -m ingestion.main --once
```

Alerts are preliminary **fire-proximity** alerts, one per field, UTC acquisition
day and threshold. Defaults are 25 km and a 48-hour maximum detection age;
`AGROSAT_FIRMS_ALERT_DISTANCE_KM` and
`AGROSAT_FIRMS_ALERT_MAX_AGE_HOURS` configure them. Stale and implausibly
future detections do not create alerts. Re-evaluation updates the same alert
and its evidence links instead of duplicating it, and removes links to
detections that no longer trigger the window. Evidence states proximity,
not a verified field fire, and includes the triggering observations,
distances, confidence and age.

## 6. HTTP API

All routes require bearer authentication and use the common pagination and
error envelopes.

| Route | Behaviour |
| --- | --- |
| `POST /ingestion/firms` | Accept `field_id`, `start_date`, `end_date`, optional `product` and `radius_km`; return `202` and the job |
| `GET /ingestion/jobs/{job_id}` | Owner-scoped job and attempt status |
| `GET /fires` | Paginated detections; optional bounded bbox, product, minimum categorical confidence (matches that level and stronger) and time filters |
| `GET /fires/{detection_id}` | Detection detail including redacted provenance |
| `GET /farms/{farm_id}/fires` | Detections near the caller's farm fields, with metre/kilometre distances and `inside_field`; radius at most 500 km |
| `GET /fire-alerts` | Paginated alerts for the caller's farms |
| `GET /farms/{farm_id}/fire-alerts` | Alerts for one caller-owned farm |

Detection catalogue/detail reads are available to authenticated users because
FIRMS detections are public scientific data. Farm-related reads are
owner-scoped and return `404` for another user's farm. A bbox must be complete,
ordered, within WGS84 bounds and no larger than 10 degrees per axis. Global
retrieval is a provider capability; the read API deliberately bounds each
geographic query rather than allowing an unbounded database scan.

See [API.md](API.md) for the shared contract.

## 7. Getting live FIRMS data

### 7.1 Get the key

Request a **free MAP_KEY** at
<https://firms.modaps.eosdis.nasa.gov/api/map_key/>. NASA sends it to the
registered email address. No payment, no account, no approval wait — the
published quota is 5,000 transactions per key per 10 minutes.

### 7.2 Provide it to AgroSat

The key is read from the environment (or the repository `.env`, which is
git-ignored). It is never committed, printed or stored:

```powershell
# for this shell only
$env:AGROSAT_FIRMS_MAP_KEY = "<your free MAP_KEY>"

# or persist it in the repository .env file
AGROSAT_FIRMS_MAP_KEY=<your free MAP_KEY>
```

### 7.3 Run the live check

```powershell
.\.venv\Scripts\python.exe scripts\firms_live_check.py
```

The script performs one real area request and prints the redacted request URL,
the detection count and the first rows. It needs no database. Add
`--field-id <uuid>` to also run the real `ingest_firms_area` task, so
detections and proximity alerts are persisted exactly as production would:

```powershell
.\.venv\Scripts\python.exe scripts\firms_live_check.py --field-id <field-uuid>
```

Useful options: `--product` (default `MODIS_SP`), `--days-ago` (default `3`),
`--latitude`, `--longitude`, `--radius-km`, `--limit`.

### 7.4 Run it as a live test

```powershell
$env:AGROSAT_RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest workers\ingestion\tests\test_firms_live.py -q -m live
```

### 7.5 Production path

Nothing about the live check is special: the same adapter runs in the worker.
Request data through the API and let the worker do the retrieval:

```powershell
# 1. request the ingestion (needs a bearer token and a field id)
$body = @{ field_id = "<field-uuid>"; start_date = "2026-12-13"; end_date = "2026-12-13" }
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/ingestion/firms `
  -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" `
  -Body ($body | ConvertTo-Json)

# 2. run the worker (separate process, talks to the database only)
.\.venv\Scripts\python.exe -m ingestion.main

# 3. read the results back
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/fires" -Headers @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/fire-alerts" -Headers @{ Authorization = "Bearer $token" }
```

An empty result is not proof that no fire occurred — consult FIRMS's
[data-availability](https://firms.modaps.eosdis.nasa.gov/api/data_availability/)
and [missing-data](https://firms.modaps.eosdis.nasa.gov/api/missing_data/)
services before drawing that conclusion.

## 8. Configuration and testing

Copy `.env.example` to `.env` and set only the values needed:

```dotenv
AGROSAT_FIRMS_MAP_KEY=
AGROSAT_FIRMS_DEFAULT_PRODUCT=VIIRS_SNPP_NRT
AGROSAT_FIRMS_ALERT_DISTANCE_KM=25
AGROSAT_FIRMS_ALERT_MAX_AGE_HOURS=48
```

Run the deterministic suite (no network and no database required for unit
tests):

```powershell
.\.venv\Scripts\python.exe -m pytest workers\ingestion\tests\test_firms_provider.py -q
.\.venv\Scripts\python.exe -m pytest apps\api\tests\test_fire_api.py -q
```

Run real PostgreSQL/PostGIS integration tests after migrations:

```powershell
$env:AGROSAT_DATABASE_URL = "postgresql+psycopg://agrosat:agrosat@localhost:5432/agrosat"
.\.venv\Scripts\alembic.exe -c apps\api\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m pytest tests\integration\test_fires_integration.py -q
```

The integration provider is an explicit stub, so these tests prove database,
queue, geometry, distance, idempotency, freshness, alert and ownership
behaviour **without claiming live provider retrieval**.

Run the separately marked live provider test only with an explicitly supplied
key:

```powershell
$env:AGROSAT_FIRMS_MAP_KEY = "<your free MAP_KEY>"
$env:AGROSAT_RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest workers\ingestion\tests\test_firms_live.py -q -m live
```

The live test is skipped unless both variables are present. Network/provider
unavailability is reported as a skip; an invalid configured credential is not a
successful data test.

## 9. Remaining limitations

- Live verification sampled the products and dates listed above; it does not
  establish continuous coverage for every product, date or location.
- The area CSV service has no stable row identifier; the deterministic key is
  AgroSat's documented surrogate, not an official NASA detection id.
- A detection response does not prove complete observation coverage. Consult
  FIRMS data-availability and missing-data services before interpreting an
  empty result as “no fire”; those auxiliary services are not yet ingested.
- There is no fire perimeter, wind/spread model, damage assessment or agronomic
  recommendation in M2.3.
- Global provider retrieval can be large and quota-consuming; field jobs use a
  bounded area and the read API applies pagination and geographic bounds.
- NASA GIBS, Sentinel-2 and SMAP remain unimplemented. GIBS work has not begun.
