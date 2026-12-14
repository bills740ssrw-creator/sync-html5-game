# AgriSignal Architecture

Status: Milestone 1 (engineering foundation). This document describes what is
built **and** the direction later milestones follow, so new code has a target.

## 1. System overview

AgriSignal transforms satellite observations, meteorological data and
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

## 5. Repository layout

See the root `README.md` for the annotated tree and local run commands.

## 6. Frontend architecture (foundation)

- Next.js App Router, TypeScript strict, Tailwind CSS v4.
- Design tokens defined once in `globals.css` (OKLCH, shadcn/ui token
  contract); components consume tokens, never raw colours.
- shadcn/ui primitives live in `src/components/ui` (owned, editable code —
  the shadcn CLI adds more via `components.json`).
- PWA: web manifest + theme/Apple meta now; service worker + offline strategy
  deferred until there is real content to cache (a prematurely cached shell
  would show stale advisories — unacceptable for warnings).

## 7. Planned evolution

1. **M2 — Data ingestion:** provider adapters (Earthdata, Copernicus), provenance-complete storage, coverage tables.
2. **M3 — Crop models:** GDD phenology, FAO-56 water balance with worked-example tests.
3. **M4 — Risk engine + advisories:** threshold rules, templated multilingual advisories.
4. **M5 — Accounts:** tenancy, RLS-based isolation, auth (docs/SECURITY.md).
5. **Beyond:** API client generation from OpenAPI, import-linter CI gate, task queue selection (e.g. Celery/Arq) only when scheduling complexity demands it.
