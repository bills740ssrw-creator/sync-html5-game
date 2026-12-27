# AgroSat Architecture

Status: Milestone 2 (M2.1, M2.2 and M2.3 implemented — schema, NASA POWER and
NASA FIRMS ingestion, fire-proximity alerts, storage abstraction, Huey worker,
`/api/v1` endpoints). This document describes what is built **and** the
direction later milestones follow, so new code has a target.

## 1. System overview

AgroSat transforms satellite observations, meteorological data and
agricultural models into actionable recommendations for farmers. It is built
as a **modular monolith**: one deployable Python runtime (API + background
workers) and one Next.js web app, with strictly enforced module boundaries
instead of a service mesh.

```
                     ┌──────────────────────────────────────────────────┐
                     │                External providers                │
                     │  NASA Earthdata · Copernicus · (later: others)   │
                     └───────────────┬──────────────────────────────────┘
                                     │ provider adapters (interchangeable)
                     ┌───────────────▼──────────────┐
                     │       workers/ingestion      │  scheduling + provenance
                     │  workers/satellite · weather │  normalised observations
                     └───────────────┬──────────────┘
                                     │ (all writes carry ObservationMetadata)
┌────────────────────┐    ┌───────────▼──────────────┐    ┌──────────────────┐
│  apps/web (Next.js)│◄───│      apps/api (FastAPI)  │◄───│ workers/         │
│  dashboards, PWA   │HTTP│  versioned REST /api/v1  │    │ crop_models      │
└────────────────────┘    └───────────┬──────────────┘    │ risk_engine      │
                                      │                   │ advisory         │
                          ┌───────────▼──────────────┐    └────────┬─────────┘
                          │ PostgreSQL + PostGIS     │◄────────────┘
                          │ WGS84 / EPSG:4326        │   (workers read+write the DB)
                          └──────────────────────────┘
```

**Data flow rule:** workers communicate only through the database. No worker
imports another worker's internals; no HTTP side channels between workers.

## 2. Component responsibilities

| Component | Owns | Must not |
| --- | --- | --- |
| `apps/api` | HTTP contract, auth, request validation, orchestration of services | business/scientific calculations, provider credentials |
| `apps/web` | Rendering, UX state, PWA shell | direct DB access, secrets, scientific logic |
| `workers/ingestion` | Provider registry, scheduling, provenance enforcement | crop science, advisory wording |
| `workers/satellite` | Scene retrieval & preparation (Sentinel-2, Landsat, MODIS/VIIRS) | weather retrieval, risk rules |
| `workers/weather` | Met time series retrieval & unit normalisation | satellite scenes |
| `workers/crop_models` | GDD phenology, FAO-56 water balance, vegetation indices | LLM calls, HTTP exposure |
| `workers/risk_engine` | Threshold rule evaluation → warnings | advisory wording |
| `workers/advisory` | Multilingual advisory composition from stored outputs | inventing measurements |
| `packages/shared_types` | GeoPoint (EPSG:4326), provenance & quality types | persistence, I/O |
| `packages/crop_catalogue` | Crop categories, definitions, registry | uncited agronomic values |
| `packages/api_client` | Typed TS client for the API (generated from OpenAPI later) | UI code |

## 3. Dependency boundaries

Allowed import directions (arrows = "may import"):

```
api routes      → services, schemas, core
services        → shared_types, crop_catalogue, db models     (never routes)
db models       → db base                                     (nothing else)
workers.*       → shared_types, crop_catalogue, db models, core
scientific code → published equations + catalogue parameters  (never LLM providers)
shared packages → stdlib + pydantic only                      (no app imports)
```

Enforced today by review + placement; a lint-time import linter is planned
with the first service extraction.

## 4. Architectural decisions (ADR summary)

- **ADR-001 — Modular monolith first.** One Python runtime, one image. The
  boundary discipline (§2, §3) is what lets a hot path (e.g. risk evaluation)
  be extracted later without a rewrite. No microservices until a real scaling
  problem exists.
- **ADR-002 — Sync SQLAlchemy 2.x with psycopg 3.** Agricultural workloads are
  read-heavy batch analytics; async adds complexity where throughput is not
  the bottleneck. Revisit for streaming endpoints only, with evidence.
- **ADR-003 — Provider abstraction.** Every external data source (NASA,
  Copernicus, later AI providers) sits behind an adapter interface owned by
  `ingestion`; nothing outside `ingestion` knows a vendor's API shape. AI
  providers, when introduced for *wording* advisories, follow the same
  pattern and can never produce scientific values.
- **ADR-004 — PostgreSQL + PostGIS, WGS84 only.** All geometries are stored
  in EPSG:4326; projections happen at compute time with explicit SRIDs.
- **ADR-005 — Coverage-aware by design.** Satellite/weather coverage is not
  uniform globally. Coverage metadata is a first-class table concept, and
  every observation carries quality flags; UI and models must degrade
  honestly when data is sparse rather than interpolate silently.
- **ADR-006 — Provenance as a type.** `shared_types.ObservationMetadata`
  (source, observed_at, ingested_at, units, quality) is mandatory on external
  data — omission is a type error, not a review comment.
- **ADR-007 — API-first versioning.** All routes live under `/api/v1`
  (docs/API.md); the web app consumes the API through `packages/api_client`,
  never through direct DB access.

Full records for the decisions below live in [`docs/adr/`](adr/README.md):

- **ADR-008 — Raster storage: COG + object storage abstraction.** Rasters are
  Cloud-Optimized GeoTIFFs held in object storage in production and on the
  local filesystem in dev/test; PostGIS stores only metadata (footprint,
  provenance, checksum, object reference). No paid object store is required.
  See [docs/adr/0008-raster-storage.md](adr/0008-raster-storage.md).
- **ADR-009 — Coordinate conventions and axis order.** WGS84 / EPSG:4326
  everywhere; the API uses explicit named `latitude`/`longitude`; GeoJSON and
  PostGIS geometry are longitude-first; conversion happens only in
  `packages/shared_types/geo.py`, pinned by tests.
  See [docs/adr/0009-coordinate-conventions.md](adr/0009-coordinate-conventions.md).
- **ADR-010 — Task queue: Huey with PostgreSQL storage.** The same
  PostgreSQL instance hosts the queue (psycopg 3, no extra service, no paid
  dependency). Covers worker lifecycle, scheduling, retry/backoff,
  idempotency, failure handling and observability.
  See [docs/adr/0010-task-queue-huey.md](adr/0010-task-queue-huey.md).
- **ADR-011 — Observation and coverage schema.** Design for `datasets`,
  `raster_assets`, `observations`, spatial/temporal coverage, quality
  metadata, units, processing level, acquisition vs. ingestion timestamps,
  provenance identifiers and explicit missing-data states.
  **Implemented in Milestone 2** — migration `0002_milestone2_core` creates
  the 16 new tables; `apps/api/tests/test_migration_parity.py` verifies the
  migration against the ORM metadata on every test run.
  See [docs/adr/0011-observation-coverage-schema.md](adr/0011-observation-coverage-schema.md).

## 5. Milestone 2: what is implemented

### 5.1 Data model

`apps/api/app/db/models/` now holds 20 tables (see
[DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)). M2.3 adds `fire_detections`,
`fire_alerts` and `fire_alert_detections`; migration `0003_milestone23_fires`
creates their constraints and PostGIS GIST indexes. Ownership is a chain —
`users → farms → fields → crop_cycles` — and every private read is filtered by
owner in SQL, not checked afterwards. Three rules are enforced by the
database itself: a missing observation needs a `missing_data_reason`, a
present value needs a unit, and every observation needs provenance. Raster
payloads never enter PostgreSQL: `raster_assets` stores an object key, a
checksum and a footprint only. Coverage is accumulated rather than overwritten:
spatial coverage keeps one row per distinct footprint, temporal coverage merges
ingestion windows (marking gaps `gappy`), and freshness timestamps never move
backwards.

### 5.2 Provider abstraction and NASA POWER

`workers/ingestion/providers/` implements the ADR-003 contract: configuration,
dataset discovery, coverage discovery, retrieval, response validation,
provenance generation, rate limiting, retries with exponential backoff and
error classification (transient / permanent / authentication). **NASA POWER and
NASA FIRMS are implemented** — there are no stubs for GIBS, Sentinel-2 or SMAP,
and no fake providers in the runtime tree.

The POWER adapter is written against the official public API (no key
required, `community=AG`). It stores the provider's native unit alongside the
normalised unit, records `-999.0` fill values as explicit missing
observations (never zero), and labels every value as a reanalysis estimate of
a ~50 km grid cell — not a measurement at the field and not a forecast. The
full reference, including the verified parameter table and the response shape
confirmed against the live service, is in
[POWER_INTEGRATION.md](POWER_INTEGRATION.md).

### 5.3 NASA FIRMS and fire-proximity alerts

The FIRMS adapter supports all nine documented area-service products without
assuming common resolution, revisit or confidence semantics. It validates CSV,
retains unknown provider columns and native values, redacts the MAP_KEY from
every stored/request URL and constructs deterministic detection identities.
There is no point-endpoint pretence: retrieval is bounding-box based.

Fire detections persist as EPSG:4326 PostGIS geometry and geography, with GIST
indexes. `ST_DWithin` and `ST_Distance` evaluate proximity to actual field
polygons in metres; an interior point has distance zero. The independent
`ingest_firms_area` Huey task records jobs, attempts and failures, then creates
idempotent, evidence-linked proximity alerts using configurable distance and
freshness thresholds. Alerts never assert a verified field fire, perimeter,
wind direction, spread or agricultural recommendation. Details:
[FIRMS_INTEGRATION.md](FIRMS_INTEGRATION.md).

### 5.4 Storage and queue

`packages/raster_storage/` implements the ADR-008 contract
(`StorageBackend`) with a local-filesystem backend for development and tests:
unique object keys, SHA-256 checksums verified on read, persisted metadata,
and path-traversal-safe key handling. POWER point observations are **not**
converted into COG files — there is nothing raster-shaped in a point series.

`app/core/queue.py` configures Huey with PostgreSQL storage (ADR-010). The
queue instance is created lazily and never connects while it is constructed;
the queue tables are created idempotently at worker start-up. The ingestion
tasks (`workers/ingestion/tasks.py`) retry three times with exponential
backoff, record every attempt in `ingestion_attempts`, and are idempotent:
each job carries a deterministic natural key and every observation/detection
carries a deterministic idempotency key.

### 5.5 HTTP API

`/api/v1` exposes authentication (Argon2id + signed HS256 JWTs), farms,
fields, crop cycles, datasets, observations, coverage, fire detections,
fire-proximity alerts and ingestion.
Pagination is applied to every collection, coordinates are exchanged through
the shared GeoJSON helpers (longitude-first), and the API never exposes
another user's farm data: a request for a foreign resource answers `404`,
not `403`, so existence is not disclosed.

### 5.6 Deliberate boundary exceptions

Two kinds of import cross the "workers never serve the API" line, both
deliberate and documented:

1. the API imports `ingestion.tasks` **only** to enqueue worker tasks;
2. the API imports the POWER parameter and FIRMS product catalogues to validate
   requests, so the API and worker cannot disagree about supported values.

Neither import gives the API any provider internals: all HTTP calls, parsing
and retry logic stay inside `workers/ingestion/providers/`.

## 6. Repository layout

See the root `README.md` for the annotated tree and local run commands.

## 7. Frontend architecture (foundation)

- Next.js App Router, TypeScript strict, Tailwind CSS v4.
- Design tokens defined once in `globals.css` (OKLCH, shadcn/ui token
  contract); components consume tokens, never raw colours.
- shadcn/ui primitives live in `src/components/ui` (owned, editable code —
  the shadcn CLI adds more via `components.json`).
- PWA: web manifest + theme/Apple meta now; service worker + offline strategy
  deferred until there is real content to cache (a prematurely cached shell
  would show stale advisories — unacceptable for warnings).

## 8. Planned evolution

1. **M2 — Data ingestion (partly delivered).** M2.1, M2.2 and M2.3 are
   implemented: the observation/coverage schema, provider abstraction, NASA
   POWER and FIRMS adapters, fire-proximity alerts, storage abstraction, Huey
   worker and `/api/v1` endpoints. **Not started, and not to be started without
   approval:** GIBS, Sentinel-2, SMAP and the object-storage backend
   implementation.
   Provider shortlist and access limits:
   [docs/FREE_DATA_POLICY.md](FREE_DATA_POLICY.md). Storage layout:
   [ADR-008](adr/0008-raster-storage.md); schema:
   [ADR-011](adr/0011-observation-coverage-schema.md).
2. **M3 — Crop models:** GDD phenology, FAO-56 water balance with worked-example tests.
3. **M4 — Risk engine + advisories:** threshold rules, templated multilingual advisories.
4. **M5 — Accounts:** tenancy, RLS-based isolation, auth (docs/SECURITY.md).
5. **Beyond:** API client generation from OpenAPI, import-linter CI gate, object-storage backend implementation. The task queue is **decided and implemented** (Huey + PostgreSQL, [ADR-010](adr/0010-task-queue-huey.md)).
