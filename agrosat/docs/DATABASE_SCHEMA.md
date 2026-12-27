# Database Schema

Reference for the AgroSat relational schema as of Milestone 2. The source of
truth is the SQLAlchemy ORM under `apps/api/app/db/models/`; the hand-written
Alembic migrations under `apps/api/migrations/versions/` must describe exactly
the same schema.

- Models: `apps/api/app/db/models/*.py`
- Naming convention: `apps/api/app/db/base.py`
- Migrations: `apps/api/migrations/versions/0001_initial_core.py`,
  `apps/api/migrations/versions/0002_milestone2_core.py`,
  `apps/api/migrations/versions/0003_milestone23_fires.py`
- Parity test: `apps/api/tests/test_migration_parity.py`
- Rationale: ADR-0011 (`docs/adr/0011-observation-coverage-schema.md`)

## 1. Conventions

| Convention | Value |
| --- | --- |
| Database | **PostgreSQL 16** with the **PostGIS** extension |
| Coordinate reference system | **WGS84 / EPSG:4326** for every geometry column (ADR-0009) |
| Primary keys | `UUID` (`uuid4` generated in Python), named `pk_<table>` |
| Flexible documents | `JSONB` for provenance, quality flags, error details and unit maps |
| Timestamps | `TIMESTAMP WITH TIME ZONE` (`DateTime(timezone=True)`); `created_at` / `updated_at` use the **database clock** (`now()`) |
| Booleans | `BOOLEAN` with an explicit server default (`true` / `false`) |
| Constraint names | deterministic, from `NAMING_CONVENTION` in `app/db/base.py` |

The naming convention is:

```python
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
```

So every constraint and index in the database has a predictable name:
`pk_…`, `uq_…`, `fk_…`, `ck_…`, `ix_…`. PostgreSQL cannot drop a constraint
without knowing its name, which is why the names are generated rather than
left to the driver.

Geometry columns use GeoAlchemy2 with `spatial_index=False` and an explicit
GiST index, so the index is visible in the migration and in the ORM:

```python
Geometry(geometry_type="POLYGON", srid=4326, spatial_index=False)
```

**Reading geometry back.** GeoAlchemy2 returns a `WKBElement` (hex EWKB) for a
geometry column read from PostgreSQL — `str(value)` is *not* EWKT. Every read
path therefore converts the value through `apps/api/app/db/geometry.py`, which
decodes the WKB and hands the coordinates to the shared helpers
(`packages/shared_types/geo.py`). The API and the ingestion worker both use
that module, so a stored geometry always reaches the application as named
longitude/latitude values.

## 2. Tables

There are **20 tables**: `crops` comes from the initial migration, 16 from the
Milestone 2 core migration and three fire tables from M2.3.

### 2.1 `users`

The account that owns farms. Passwords are stored as Argon2id hashes; the
table never holds a plaintext password.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_users`, default `uuid4` |
| `email` | `VARCHAR(320)` | NOT NULL, unique (`ix_users_email`) |
| `password_hash` | `VARCHAR(255)` | NOT NULL |
| `display_name` | `VARCHAR(120)` | NOT NULL |
| `preferred_language` | `VARCHAR(16)` | NOT NULL, default `en` |
| `is_active` | `BOOLEAN` | NOT NULL, default `true` |
| `last_login_at` | `TIMESTAMPTZ` | nullable |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Indexes: unique `ix_users_email`.

### 2.2 `farms`

A named farm belonging to one user.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_farms`, default `uuid4` |
| `owner_id` | `UUID` | NOT NULL, FK → `users.id` **ON DELETE CASCADE** (`fk_farms_owner_id_users`) |
| `name` | `VARCHAR(160)` | NOT NULL |
| `country_code` | `VARCHAR(2)` | NOT NULL |
| `administrative_region` | `VARCHAR(120)` | nullable |
| `location` | `geometry(POINT,4326)` | nullable |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Constraints: unique `uq_farms_owner_id_name` (`owner_id`, `name`).
Indexes: `ix_farms_owner_id`, **GiST** `ix_farms_location`.

### 2.3 `fields`

A management unit inside a farm. The boundary is the authoritative geometry;
the centroid is what the ingestion worker requests from the provider.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_fields`, default `uuid4` |
| `farm_id` | `UUID` | NOT NULL, FK → `farms.id` **ON DELETE CASCADE** (`fk_fields_farm_id_farms`) |
| `name` | `VARCHAR(160)` | NOT NULL |
| `boundary` | `geometry(POLYGON,4326)` | NOT NULL |
| `area` | `DOUBLE` | NOT NULL |
| `area_unit` | `VARCHAR(16)` | NOT NULL, default `ha` |
| `centroid` | `geometry(POINT,4326)` | NOT NULL |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Constraints: unique `uq_fields_farm_id_name` (`farm_id`, `name`).
Indexes: `ix_fields_farm_id`, **GiST** `ix_fields_boundary`, **GiST**
`ix_fields_centroid`.

### 2.4 `crop_cycles`

One growing season on one field.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_crop_cycles`, default `uuid4` |
| `field_id` | `UUID` | NOT NULL, FK → `fields.id` **ON DELETE CASCADE** (`fk_crop_cycles_field_id_fields`) |
| `crop_code` | `VARCHAR(64)` | NOT NULL |
| `variety` | `VARCHAR(120)` | nullable |
| `sowing_date` | `DATE` | nullable |
| `expected_harvest_date` | `DATE` | nullable |
| `status` | `VARCHAR(24)` | NOT NULL, default `planned` |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_crop_cycles_status_valid` — `status IN ('planned', 'sown',
'growing', 'harvested', 'failed', 'cancelled')`;
`ck_crop_cycles_dates_ordered` — the expected harvest date must not precede the
sowing date.
Index: `ix_crop_cycles_field_id`.

### 2.5 `crops`

The crop catalogue. Agronomic parameters (such as `gdd_base_temp_c`) are
nullable and only populated with a citation in the neighbouring documentation
(AGENTS.md §3).

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_crops`, default `uuid4` |
| `slug` | `VARCHAR(80)` | NOT NULL, unique (`ix_crops_slug`) |
| `name` | `VARCHAR(120)` | NOT NULL |
| `scientific_name` | `VARCHAR(160)` | nullable |
| `category` | `VARCHAR(40)` | NOT NULL, default `other` |
| `gdd_base_temp_c` | `FLOAT` | nullable |
| `provenance_notes` | `TEXT` | nullable |
| `is_active` | `BOOLEAN` | NOT NULL, default `true` |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Index: unique `ix_crops_slug`.

### 2.6 `datasets`

The registry of every dataset the platform knows about — one row per
provider dataset (for example `POWER_AG_DAILY_POINT`).

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_datasets`, default `uuid4` |
| `provider` | `VARCHAR(64)` | NOT NULL |
| `dataset_code` | `VARCHAR(96)` | NOT NULL, unique (`ix_datasets_dataset_code`) |
| `name` | `VARCHAR(200)` | NOT NULL |
| `description` | `TEXT` | nullable |
| `spatial_resolution` | `FLOAT` | nullable (nominal grid spacing in degrees) |
| `temporal_resolution` | `VARCHAR(32)` | nullable (`daily`, `monthly`, `climatology`, …) |
| `units` | `JSONB` | nullable (parameter code → unit) |
| `documentation_url` | `VARCHAR(500)` | nullable |
| `license_information` | `VARCHAR(255)` | NOT NULL |
| `enabled` | `BOOLEAN` | NOT NULL, default `true` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Indexes: unique `ix_datasets_dataset_code`, `ix_datasets_provider`.

### 2.7 `observations`

The measurement table. One row per variable, period and field — including
rows that record an **absence** (see §4).

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_observations`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE RESTRICT** (`fk_observations_dataset_id_datasets`) |
| `field_id` | `UUID` | nullable, FK → `fields.id` **ON DELETE CASCADE** (`fk_observations_field_id_fields`) |
| `idempotency_key` | `VARCHAR(200)` | NOT NULL, unique (`uq_observations_idempotency_key`) |
| `observation_type` | `VARCHAR(32)` | NOT NULL (e.g. `daily_mean`, `daily_max`, `monthly_total`) |
| `variable` | `VARCHAR(64)` | NOT NULL (the provider parameter code) |
| `value` | `FLOAT` | nullable — NULL means "explicitly missing" |
| `unit` | `VARCHAR(24)` | nullable, but required when `value` is present |
| `observed_at` | `TIMESTAMPTZ` | NOT NULL (start of the observation period) |
| `period_end` | `TIMESTAMPTZ` | nullable (end of the observation period) |
| `published_at` | `TIMESTAMPTZ` | nullable (when the provider published the value) |
| `ingested_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |
| `spatial_resolution` | `FLOAT` | nullable (nominal grid spacing in degrees) |
| `quality_flags` | `JSONB` | nullable |
| `provenance` | `JSONB` | **NOT NULL** |
| `missing_data_reason` | `VARCHAR(64)` | nullable, required when `value` is NULL |

Checks: `ck_observations_value_or_missing_reason`, `ck_observations_reason_only_when_missing`,
`ck_observations_value_has_unit`, `ck_observations_provenance_required` (§4).
Indexes: `ix_observations_dataset_id`, `ix_observations_dataset_variable_time`
(`dataset_id`, `variable`, `observed_at`), `ix_observations_field_id`,
`ix_observations_observed_at`.

### 2.8 `raster_assets`

Metadata for a raster product. **The payload never lives in the database** —
see §5.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_raster_assets`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE RESTRICT** (`fk_raster_assets_dataset_id_datasets`) |
| `object_key` | `VARCHAR(512)` | NOT NULL (key in the storage backend) |
| `storage_backend` | `VARCHAR(32)` | NOT NULL (`local` or `object`) |
| `file_format` | `VARCHAR(16)` | NOT NULL, default `COG` |
| `checksum_sha256` | `VARCHAR(64)` | NOT NULL |
| `byte_size` | `BIGINT` | nullable |
| `crs` | `VARCHAR(16)` | NOT NULL, default `EPSG:4326` |
| `resolution_x` / `resolution_y` | `FLOAT` | nullable |
| `footprint` | `geometry(POLYGON,4326)` | NOT NULL |
| `acquired_at` | `TIMESTAMPTZ` | nullable |
| `ingested_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |
| `metadata` | `JSONB` | nullable |

Checks: `ck_raster_assets_crs_wgs84` — `crs = 'EPSG:4326'`.
Constraints: unique `uq_raster_assets_storage_backend_object_key`
(`storage_backend`, `object_key`).
Indexes: `ix_raster_assets_dataset_id`, **GiST** `ix_raster_assets_footprint`.

### 2.9 `spatial_coverage`

Where a dataset has data, for one variable.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_spatial_coverage`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE CASCADE** (`fk_spatial_coverage_dataset_id_datasets`) |
| `variable` | `VARCHAR(64)` | nullable (NULL = the whole dataset) |
| `geometry` | `geometry(POLYGON,4326)` | NOT NULL |
| `coverage_ratio` | `FLOAT` | nullable |
| `status` | `VARCHAR(16)` | NOT NULL |
| `valid_from` / `valid_to` | `TIMESTAMPTZ` | nullable |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_spatial_coverage_status_valid` — `status IN ('available',
'partial', 'unavailable')`.
Indexes: `ix_spatial_coverage_dataset_id`, **GiST**
`ix_spatial_coverage_geometry`.

One row is kept per distinct footprint and dataset/variable: ingesting another
field adds its footprint (compared with `ST_Equals` in PostGIS) instead of
replacing the previous one, and re-ingesting the same footprint updates that
row.

### 2.10 `temporal_coverage`

Which periods a dataset covers, and how completely.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_temporal_coverage`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE CASCADE** |
| `variable` | `VARCHAR(64)` | nullable |
| `start_at` / `end_at` | `TIMESTAMPTZ` | NOT NULL |
| `expected_interval_s` | `INTEGER` | nullable |
| `actual_count` | `INTEGER` | NOT NULL, default `0` |
| `expected_count` | `INTEGER` | nullable |
| `latency_s` | `INTEGER` | nullable |
| `status` | `VARCHAR(16)` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_temporal_coverage_status_valid` — `status IN ('complete', 'gappy',
'delayed', 'not_applicable')`.
Index: `ix_temporal_coverage_dataset_id`.

The row is merged per ingestion window, not overwritten: `start_at`/`end_at`
span the earliest to latest ingested window, `actual_count` accumulates newly
stored observations, and disjoint windows mark the row `gappy`. Freshness rows
likewise keep the newest observed/ingested timestamps so re-ingesting older
data never moves them backwards.

### 2.11 `provider_availability`

Whether a provider is currently reachable.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_provider_availability`, default `uuid4` |
| `provider` | `VARCHAR(64)` | NOT NULL |
| `dataset_id` | `UUID` | nullable, FK → `datasets.id` **ON DELETE CASCADE** |
| `status` | `VARCHAR(16)` | NOT NULL |
| `checked_at` | `TIMESTAMPTZ` | NOT NULL |
| `detail` | `TEXT` | nullable |

Checks: `ck_provider_availability_status_valid` — `status IN ('available',
'degraded', 'unavailable')`.
Indexes: `ix_provider_availability_dataset_id`, `ix_provider_availability_provider`.

### 2.12 `acquisition_status`

Whether a specific product of a provider was acquired.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_acquisition_status`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE CASCADE** |
| `provider_product_id` | `VARCHAR(255)` | NOT NULL |
| `status` | `VARCHAR(16)` | NOT NULL |
| `attempted_at` | `TIMESTAMPTZ` | nullable |
| `detail` | `TEXT` | nullable |

Checks: `ck_acquisition_status_status_valid` — `status IN ('pending',
'acquired', 'failed', 'skipped')`.
Constraints: unique `uq_acquisition_status_dataset_product` (`dataset_id`,
`provider_product_id`).
Index: `ix_acquisition_status_dataset_id`.

### 2.13 `data_freshness`

How recent the data of a dataset is, per variable.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_data_freshness`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE CASCADE** |
| `variable` | `VARCHAR(64)` | NOT NULL |
| `latest_observed_at` | `TIMESTAMPTZ` | nullable |
| `latest_ingested_at` | `TIMESTAMPTZ` | nullable |
| `status` | `VARCHAR(16)` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_data_freshness_status_valid` — `status IN ('fresh', 'stale',
'unknown')`.
Constraints: unique `uq_data_freshness_dataset_variable` (`dataset_id`,
`variable`).
Index: `ix_data_freshness_dataset_id`.

### 2.14 `quality_information`

Counters for quality flags, per dataset and variable.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_quality_information`, default `uuid4` |
| `dataset_id` | `UUID` | NOT NULL, FK → `datasets.id` **ON DELETE CASCADE** |
| `variable` | `VARCHAR(64)` | NOT NULL |
| `quality_flag` | `VARCHAR(64)` | NOT NULL |
| `count` | `INTEGER` | NOT NULL, default `0` |
| `details` | `JSONB` | nullable |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Constraints: unique `uq_quality_information_dataset_var_flag` (`dataset_id`,
`variable`, `quality_flag`).
Index: `ix_quality_information_dataset_id`.

### 2.15 `provider_status`

The last known health of a provider (and optionally of one of its datasets).

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_provider_status`, default `uuid4` |
| `provider` | `VARCHAR(64)` | NOT NULL |
| `dataset_code` | `VARCHAR(96)` | nullable |
| `status` | `VARCHAR(16)` | NOT NULL |
| `last_success_at` / `last_failure_at` | `TIMESTAMPTZ` | nullable |
| `latency_ms` | `INTEGER` | nullable |
| `error_message` | `TEXT` | nullable |
| `details` | `JSONB` | nullable |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_provider_status_status_valid` — `status IN ('available',
'degraded', 'unavailable')`.
Constraints: unique `uq_provider_status_provider_dataset` (`provider`,
`dataset_code`).
Index: `ix_provider_status_provider`.

### 2.16 `ingestion_jobs`

One requested ingestion run.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_ingestion_jobs`, default `uuid4` |
| `provider` | `VARCHAR(64)` | NOT NULL (`NASA_POWER`) |
| `dataset_id` | `UUID` | nullable, FK → `datasets.id` **ON DELETE SET NULL** |
| `job_type` | `VARCHAR(64)` | NOT NULL (e.g. `power_daily_point`) |
| `status` | `VARCHAR(16)` | NOT NULL, default `pending` |
| `idempotency_key` | `VARCHAR(200)` | NOT NULL, unique (`uq_ingestion_jobs_idempotency_key`) |
| `field_id` | `UUID` | nullable, FK → `fields.id` **ON DELETE SET NULL** |
| `requested_by_user_id` | `UUID` | nullable, FK → `users.id` **ON DELETE SET NULL** |
| `requested_start` / `requested_end` | `TIMESTAMPTZ` | nullable |
| `requested_parameters` | `JSONB` | nullable |
| `requested_point` | `geometry(POINT,4326)` | nullable |
| `requested_area` | `geometry(POLYGON,4326)` | nullable |
| `attempt_count` | `INTEGER` | NOT NULL, default `0` |
| `max_attempts` | `INTEGER` | NOT NULL, default `3` |
| `started_at` / `completed_at` | `TIMESTAMPTZ` | nullable |
| `error_detail` | `JSONB` | nullable |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Checks: `ck_ingestion_jobs_status_valid` — `status IN ('pending', 'running',
'succeeded', 'failed', 'partial')`.
Indexes: `ix_ingestion_jobs_dataset_id`, `ix_ingestion_jobs_field_id`,
`ix_ingestion_jobs_provider`, `ix_ingestion_jobs_status`.

### 2.17 `ingestion_attempts`

One execution attempt of an ingestion job.

| Column | Type | Constraints |
| --- | --- | --- |
| `id` | `UUID` | PK `pk_ingestion_attempts`, default `uuid4` |
| `job_id` | `UUID` | NOT NULL, FK → `ingestion_jobs.id` **ON DELETE CASCADE** (`fk_ingestion_attempts_job_id_ingestion_jobs`) |
| `attempt_number` | `INTEGER` | NOT NULL |
| `status` | `VARCHAR(16)` | NOT NULL |
| `started_at` | `TIMESTAMPTZ` | NOT NULL |
| `completed_at` | `TIMESTAMPTZ` | nullable |
| `duration_ms` | `INTEGER` | nullable |
| `error_type` | `VARCHAR(120)` | nullable |
| `error_message` | `TEXT` | nullable |
| `http_status` | `INTEGER` | nullable |
| `records_written` | `INTEGER` | NOT NULL, default `0` |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL, `now()` |

Constraints: unique `uq_ingestion_attempts_job_number` (`job_id`,
`attempt_number`).
Index: `ix_ingestion_attempts_job_id`.

### 2.18 `fire_detections`

One satellite fire-pixel detection from NASA FIRMS. It is not a perimeter or a
verified farm fire. `location` and `location_geog` store the same EPSG:4326
point for geometry intersection and metre-based geography queries.

Important columns: `dataset_id` (FK → `datasets`, RESTRICT), `provider`,
`product_code`, `satellite`, `instrument`, `collection`, `latitude`,
`longitude`, `acquired_at`, `ingested_at`, `confidence`, `confidence_raw`,
`brightness`, `brightness_uncertainty`, `frp`, `version`, `day_night`,
`source_id`, `idempotency_key`, `units`, `quality_flags` and `provenance`.
Measurements are nullable: missing provider values never become zero.

Constraints include coordinate/FRP ranges, non-empty provenance, unique
`idempotency_key`, and unique `(product_code, source_id)`. Indexes include
`ix_fire_detections_location` and `ix_fire_detections_location_geog` (GiST),
plus product/acquisition lookup indexes.

### 2.19 `fire_alerts`

One idempotent fire-proximity alert per field, UTC detection day and threshold.
Columns carry the ownership chain (`field_id`, `farm_id`),
`nearest_detection_id`, `alert_type`, `distance_m`, `threshold_m`, `confidence`,
`detection_age_hours`, `detection_count`, `status`, evaluation/expiry window and
JSON `evidence`. Foreign keys to fields, farms and the nearest detection cascade
with their owning records; `idempotency_key` is unique.

### 2.20 `fire_alert_detections`

Evidence link between one alert and each triggering detection. Columns:
`alert_id`, `detection_id`, `distance_m`, `rank`. The composite primary key is
`(alert_id, detection_id)`; both foreign keys cascade. It lets an alert be
audited back to every stored observation without duplicating detections.

## 3. Entity relationships

```mermaid
erDiagram
    users ||--o{ farms : owns
    farms ||--o{ fields : contains
    fields ||--o{ crop_cycles : hosts
    users ||--o{ ingestion_jobs : requests

    datasets ||--o{ observations : holds
    fields ||--o{ observations : measured_at
    datasets ||--o{ raster_assets : references
    datasets ||--o{ spatial_coverage : covers
    datasets ||--o{ temporal_coverage : covers
    datasets ||--o{ provider_availability : offered_by
    datasets ||--o{ acquisition_status : acquires
    datasets ||--o{ data_freshness : fresh_for
    datasets ||--o{ quality_information : quality_of
    datasets ||--o{ ingestion_jobs : targets

    ingestion_jobs ||--o{ ingestion_attempts : retries

    users {
        uuid id PK
        varchar email UK
    }
    farms {
        uuid id PK
        uuid owner_id FK
        geometry location
    }
    fields {
        uuid id PK
        uuid farm_id FK
        geometry boundary
        geometry centroid
    }
    crop_cycles {
        uuid id PK
        uuid field_id FK
        varchar crop_code
        varchar status
    }
    crops {
        uuid id PK
        varchar slug UK
    }
    datasets {
        uuid id PK
        varchar dataset_code UK
        varchar provider
    }
    observations {
        uuid id PK
        uuid dataset_id FK
        uuid field_id FK
        varchar idempotency_key UK
        float value
        jsonb provenance
    }
    raster_assets {
        uuid id PK
        uuid dataset_id FK
        varchar object_key
        geometry footprint
    }
    spatial_coverage {
        uuid id PK
        uuid dataset_id FK
        geometry geometry
    }
    temporal_coverage {
        uuid id PK
        uuid dataset_id FK
    }
    provider_availability {
        uuid id PK
        uuid dataset_id FK
        varchar provider
    }
    acquisition_status {
        uuid id PK
        uuid dataset_id FK
        varchar provider_product_id
    }
    data_freshness {
        uuid id PK
        uuid dataset_id FK
        varchar variable
    }
    quality_information {
        uuid id PK
        uuid dataset_id FK
        varchar quality_flag
    }
    provider_status {
        uuid id PK
        varchar provider
    }
    ingestion_jobs {
        uuid id PK
        uuid field_id FK
        uuid requested_by_user_id FK
        varchar idempotency_key UK
    }
    ingestion_attempts {
        uuid id PK
        uuid job_id FK
        integer attempt_number
    }
```

Three chains run through the schema:

- **Ownership:** `users → farms → fields → crop_cycles`, with `observations`
  hanging off the field.
- **Datasets:** `datasets → observations`, `datasets → raster_assets`, and
  `datasets →` each of the six coverage tables.
- **Ingestion:** `ingestion_jobs → ingestion_attempts`, with the job pointing
  at the field, the requesting user and (after it is known) the dataset.

## 4. The three database-enforced data-quality rules

The `observations` table carries four check constraints; three of them are the
platform's data-quality contract and they are enforced by **PostgreSQL**, not
only by application code.

| Rule | Constraint | SQL |
| --- | --- | --- |
| A missing observation must say why it is missing | `ck_observations_value_or_missing_reason` | `value IS NOT NULL OR missing_data_reason IS NOT NULL` |
| A present value must carry a unit | `ck_observations_value_has_unit` | `value IS NULL OR unit IS NOT NULL` |
| Every observation must carry provenance | `ck_observations_provenance_required` | `provenance IS NOT NULL` |

A fourth constraint closes the loop:
`ck_observations_reason_only_when_missing` — `value IS NULL OR
missing_data_reason IS NULL` — so a missing-data reason may only be recorded
on a row that has no value.

The consequences, in plain terms:

- **Missing data is never zero.** A value that the provider did not report is
  stored with `value = NULL` and a `missing_data_reason` (for NASA POWER:
  `provider_fill_value`). Writing `0` would be a fabricated measurement.
- **Missing data is never an absent row.** The observation still exists, with
  its `observed_at`, unit, quality flags and provenance, so the gap is
  explicit and countable.
- **A present value without a unit is rejected** by the database.
- **An observation without provenance is rejected** by the database.

## 5. Raster assets store metadata only

`raster_assets` holds **no raster bytes**. There is no `BYTEA` column, no
payload column and no inline blob: the table stores the object key, the
storage backend, the checksum, the footprint and the format, and the file
itself lives in the storage backend.

| Field | Purpose |
| --- | --- |
| `object_key` | the key of the object in the storage backend |
| `storage_backend` | `local` (filesystem, development) or `object` (production) |
| `checksum_sha256` | SHA-256 of the payload, verified on read |
| `file_format` | `COG` by default |
| `footprint` | `geometry(POLYGON,4326)` with a GiST index |
| `crs` | constrained to `EPSG:4326` |

The storage abstraction is defined in `packages/raster_storage/base.py`, with
a local filesystem implementation in `packages/raster_storage/local.py`.
Rationale and the object-key scheme are in
[ADR-0008](adr/0008-raster-storage.md). The parity test asserts that the
`raster_assets` table definition contains no `BYTEA`.

## 6. Coverage tables are dataset-specific

The six coverage tables answer six different questions **per dataset**:

| Table | Question |
| --- | --- |
| `spatial_coverage` | *Where* does this dataset have data? |
| `temporal_coverage` | *Which periods* does this dataset cover, and how completely? |
| `provider_availability` | Is the provider currently reachable? |
| `acquisition_status` | Was this specific product acquired? |
| `data_freshness` | How recent is the data? |
| `quality_information` | How many values carry a given quality flag? |

Each of them has a `dataset_id` foreign key with `ON DELETE CASCADE`, so the
metadata of a dataset disappears together with the dataset.

**Coverage is never inferred from another dataset.** A dataset that has no
spatial coverage row has no *recorded* spatial coverage — the platform does
not assume that one provider's footprint applies to another, and it never
fabricates a coverage geometry. This is the "coverage is not uniform" rule
from AGENTS.md §2 and ADR-0011.

## 7. Migrations

The revision chain is:

```text
0001_initial_core  →  0002_milestone2_core  →  0003_milestone23_fires  (head)
```

- `0001_initial_core` creates `crops` and runs
  `CREATE EXTENSION IF NOT EXISTS postgis;` — the PostGIS extension is
  enabled by the first migration, so it must be installed on the server
  before migrating.
- `0002_milestone2_core` (`down_revision = "0001_initial_core"`) creates the
  core 16 tables, their constraints and their indexes.
- `0003_milestone23_fires` (`down_revision = "0002_milestone2_core"`) creates
  the three fire tables, their constraints and their PostGIS indexes.

Apply the migrations from the `apps/api` directory (PowerShell):

```powershell
cd apps\api
..\..\.venv\Scripts\alembic.exe upgrade head
cd ..\..
```

Render the SQL without touching a database (useful for review or for a DBA):

```powershell
cd apps\api
..\..\.venv\Scripts\alembic.exe upgrade head --sql
cd ..\..
```

The Alembic environment (`apps/api/migrations/env.py`) reads the URL from
`AGROSAT_DATABASE_URL`; the URL is **not** stored in `alembic.ini`. If the
variable is missing, the migration stops with "AGROSAT_DATABASE_URL is not
configured. Copy .env.example to .env or export the variable before running
migrations."

`apps/api/tests/test_migration_parity.py` renders the whole chain offline
(`alembic upgrade head --sql`) and compares it with the ORM metadata: every
ORM table must exist in the SQL, every column must match exactly, the
check-constraint names must be identical, the geometry columns must be
created with the EPSG:4326 SRID and GiST indexes, and `raster_assets` must
not contain a `BYTEA` column. The migrations are hand-written (autogenerate
needs a live database), so this test is what keeps the two in step.
