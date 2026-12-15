# ADR-0011: Observation and coverage schema (proposed)

- **Status:** **Proposed** — schema documented here, **not yet implemented**
  (no tables, no migration, no ORM models in this milestone).
- **Date:** 2026-12-15
- **Scope:** How external observations, their provenance, quality and coverage
  are represented.

## Context

AgriSignal must represent global observations that differ in:

- **spatial resolution** (10 m Sentinel-2 … ~31 km ERA5),
- **units** (mm, °C, m³/m³, dimensionless indices, W/m²),
- **timestamps** (acquisition vs. production vs. ingestion vs. publication),
- **quality** (provider QC flags, cloud masks, pixel counts, uncertainties),
- **processing level** (L1C, L2A, L3, L4, reanalysis, forecast),
- **geometry** (point, time series, raster footprint, bounding box, polygon),
- **availability** (observed, missing, not-yet-available, not-applicable).

A naïve "value + time + lat/lon" table cannot represent these, and any model
downstream would then have to guess. The schema must make omissions
impossible to express silently: an observation without provenance, units or
quality must not be storable.

## Decision (proposed schema)

### 1. `datasets` — provider/product catalogue

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `provider` | text | `NASA`, `Copernicus`, … (organisation) |
| `dataset` | text | `Sentinel-2 L2A`, `GPM IMERG`, `ERA5-Land` |
| `collection` | text NULL | provider collection/version id |
| `provider_product_id` | text NULL | native product/scene identifier |
| `title` | text | human label |
| `description` | text NULL | |
| `licence` | text | licence identifier + URL (required) |
| `attribution` | text | required attribution string for display |
| `landing_page` | text NULL | URL |
| `processing_levels` | text[] | e.g. `{L1C,L2A}` |
| `nominal_resolution_m` | float NULL | nominal, at the dataset level |
| `temporal_resolution_s` | int NULL | |
| `is_active` | bool | retired products are kept for provenance |
| `created_at` / `updated_at` | timestamptz | |

Rationale: one row per *catalogue product*; per-scene variability lives in
`observations`. Keeping `licence`/`attribution` on the dataset row means
attribution cannot be forgotten when a scene is displayed.

### 2. `raster_assets` — object storage metadata (ADR-0008)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `dataset_id` | UUID FK → `datasets` | |
| `object_uri` | text | `raster://bucket/…` or local path URI |
| `format` | text | `COG` (and `source_format` for the provider original) |
| `checksum_sha256` | text | required |
| `byte_size` | bigint | |
| `footprint` | geometry(Polygon, 4326) | required, GiST indexed |
| `bbox_min_lon`, `bbox_min_lat`, `bbox_max_lon`, `bbox_max_lat` | double | explicit, for cheap filtering |
| `crs` | text | `EPSG:4326` |
| `width_px`, `height_px` | int | |
| `resolution_x_m`, `resolution_y_m` | float NULL | **per-axis spatial resolution** |
| `nodata_value` | float NULL | |
| `band_count` | int | |
| `band_metadata` | jsonb | per-band: name, unit, dtype, scale, offset, nodata |
| `created_at` | timestamptz | ingestion time of the object |

Checksums make re-ingestion idempotent (ADR-0010) and make object loss
detectable.

### 3. `observations` — the central fact table

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `dataset_id` | UUID FK | provenance: what product |
| `provider_product_id` | text NULL | provenance: which native scene/product |
| `observation_type` | text | `raster_asset`, `point_measurement`, `time_series`, `image` |
| `geometry` | geometry(Point, 4326) NULL | for point measurements |
| `footprint` | geometry(Polygon, 4326) NULL | for raster/image observations |
| `variable` | text | e.g. `ndvi`, `precipitation`, `soil_moisture`, `fire_detection` |
| `value` | double precision NULL | **NULL is legal only with an explicit status** (see §5) |
| `unit` | text | required when `value` is not NULL (e.g. `mm`, `degC`, `1`) |
| `value_min` / `value_max` | double NULL | for ranges/uncertainty envelopes |
| `uncertainty` | double NULL | documented meaning per variable |
| `observed_at` | timestamptz | **acquisition time** — when the phenomenon was observed |
| `source_timestamp` | timestamptz NULL | provider's own timestamp (may differ) |
| `published_at` | timestamptz NULL | when the provider published it |
| `ingested_at` | timestamptz | when AgriSignal stored it |
| `processing_level` | text | e.g. `L2A`, `L4`, `reanalysis`, `forecast` |
| `is_forecast` | bool | observed vs. forecast — never conflate |
| `resolution_x_m` / `resolution_y_m` | double NULL | observation-level resolution (may differ from dataset nominal) |
| `quality_flag` | text | `good` / `suspect` / `bad` / `missing` (normalised) |
| `native_quality` | text NULL | provider QC verbatim (e.g. MODIS QC bits) |
| `quality_metrics` | jsonb | pixel counts, cloud %, uncertainty stats |
| `coverage_status` | text | see §5 |
| `raster_asset_id` | UUID FK NULL | link to the COG object |
| `variables` | jsonb NULL | multi-variable payloads (e.g. band stats) |
| `created_at` | timestamptz | |

Indexes: `(dataset_id, variable, observed_at)`, `(observed_at)`, GiST on
`geometry`/`footprint`, and partial indexes for `coverage_status <> 'missing'`.

### 4. Coverage tables — what *is* available, over what area and time

Availability is a first-class concept (ADR-005): a farmer's parcel may have
no cloud-free Sentinel-2 scene for six weeks.

**`spatial_coverage`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `dataset_id` | UUID FK | |
| `variable` | text NULL | NULL = product-level coverage |
| `geometry` | geometry(Polygon, 4326) | the covered area (may be global) |
| `resolution_x_m` / `resolution_y_m` | double | |
| `valid_from` / `valid_to` | timestamptz | temporal extent of this coverage claim |
| `coverage_ratio` | double NULL | fraction of the area actually observed (e.g. 0.82 after cloud masking) |
| `status` | text | `available`, `partial`, `unavailable` |
| `created_at` | timestamptz | |

**`temporal_coverage`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `dataset_id` | UUID FK | |
| `variable` | text NULL | |
| `start_at` / `end_at` | timestamptz | contiguous period the dataset covers |
| `expected_interval_s` | int NULL | nominal cadence (e.g. 300 s for IMERG) |
| `actual_count` | int | observations actually stored in the period |
| `expected_count` | int NULL | expected from the cadence |
| `latency_s` | int NULL | observed ingest latency (publication → ingestion) |
| `status` | text | `complete`, `gappy`, `delayed`, `not_applicable` |

These two tables let the UI and the models answer "is there usable data here
and now?" **without** scanning observations.

### 5. Missing-data representation (explicit)

`value IS NULL` is permitted **only** with a `coverage_status` that says why:

| `coverage_status` | Meaning | `value` |
| --- | --- | --- |
| `observed` | measurement exists | required |
| `missing` | provider had no valid measurement (e.g. cloud, no station) | NULL |
| `not_yet_available` | expected, but not published/ingested yet | NULL |
| `not_applicable` | variable not defined for this product/area | NULL |
| `below_threshold` | measured but filtered by a documented rule | may be NULL |

A constraint (`CHECK`) enforces this pairing, so "silent NULL" is
unrepresentable. Models must treat `missing` and `not_yet_available`
differently: the first is a measurement fact, the second is a latency fact.

### 6. Units

`unit` is a required text code on every valued observation, using a small
controlled vocabulary (`mm`, `degC`, `K`, `m3_m3`, `W_m2`, `dimensionless`,
`m`, `s`, `count`, `ha`). Unit conversion is performed in exactly one
normalisation layer, with tests; stored values keep their source unit so the
original is never lost.

### 7. Provenance and identifiers

- Every observation points to a `datasets` row (provider, dataset, collection,
  licence, attribution) and optionally to `raster_assets` (object URI,
  checksum, footprint).
- `provider_product_id` preserves the provider's own identifier so any value
  can be traced back to the source without AgriSignal's internal ids.
- `source_timestamp`, `published_at`, `ingested_at` and `observed_at` are
  stored separately — conflating them is how "yesterday's data" becomes
  "today's observation" in a product that issues warnings.

### 8. How this maps onto the existing code

- `packages/shared_types/observations.py` (`SourceRef`, `ObservationMetadata`,
  `QualityFlag`) is the **Python-side contract** for the same concepts and
  should map 1:1 onto these tables.
- `packages/shared_types/geo.py` `GeoPoint` is the coordinate contract
  (ADR-0009); the `geometry` columns store the same values as PostGIS
  geometry with X = longitude.
- The `crops` table already in the database holds crop configuration; the
  proposed tables hold **observations**, not agronomy.

## Consequences

- **Pros:** resolution, units, quality, timing and missingness are explicit
  and queryable; coverage can be answered without scanning observations;
  provenance and attribution cannot be forgotten; the schema supports
  heterogeneous global products without special-casing.
- **Cons:** wide tables with many nullable columns (denormalised trade-off for
  query simplicity); `jsonb` columns (`band_metadata`, `quality_metrics`,
  `variables`) trade strict typing for flexibility — mitigate with schema
  validation at the ingest boundary; more tables to maintain.
- Time-series variables are stored as many rows rather than wide time-series
  tables — simple, but row counts grow; revisit only if measured performance
  demands it.

## Not decided yet

- Whether to add hypertable-style partitioning on `observed_at` (PostgreSQL
  declarative partitioning) before long archives land.
- Whether forecasts live in the same table (with `is_forecast`) or a sibling
  table — currently the same table with an explicit flag.
- Exact controlled vocabulary governance for units and processing levels.

## Verification (when implemented)

- Constraint tests: valued observations require a unit and a quality flag;
  NULL values require an explicit `coverage_status`.
- Round-trip tests: ingest a *synthetic, clearly-labelled* fixture (never a
  fabricated real observation) through the normaliser and assert the stored
  row preserves source units, timestamps and provenance.
- Coverage tests: a gappy period produces `gappy` temporal coverage and
  `missing` observations with reasons — never a silent NULL.
- Cross-checks that `ingested_at >= published_at >= observed_at` holds for
  non-forecast observations.
