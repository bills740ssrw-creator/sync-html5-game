# AgriSignal

Global agricultural intelligence and early-warning platform: satellite
observations, meteorological data and agricultural models turned into
actionable, understandable recommendations for farmers.

**Status: Milestone 2 — data foundation.** The engineering skeleton (M1) plus
end-to-end data paths: the observation/coverage schema, a reusable provider
abstraction with **NASA POWER and NASA FIRMS** adapters, PostGIS fire
detections and evidence-backed proximity alerts, a local raster/object storage
backend, Huey ingestion workers and the versioned `/api/v1` HTTP surface.
Agronomic **models** are deliberately not implemented yet (see
`docs/AGRICULTURAL_MODELS.md` for why). GIBS, Sentinel-2 and SMAP remain
candidates, not placeholders.

## Repository structure

```
agrisignal/
├── apps/
│   ├── api/                  # FastAPI service (modular monolith entrypoint)
│   │   ├── app/
│   │   │   ├── api/          # routes + deps (thin HTTP layer)
│   │   │   ├── core/         # settings, logging, db engine
│   │   │   ├── db/           # SQLAlchemy 2.x models
│   │   │   ├── schemas/      # Pydantic API contracts
│   │   │   ├── services/     # domain services (no HTTP types)
│   │   │   └── main.py       # app factory
│   │   ├── migrations/       # Alembic
│   │   ├── alembic.ini
│   │   └── tests/
│   └── web/                  # Next.js 15 + TS + Tailwind v4 + shadcn-style UI
│       └── src/              # app router, components/ui, lib, PWA manifest
├── scripts/                  # operator helpers (firms_live_check.py)
├── workers/                  # background modules (same runtime; see workers/README.md)
│   ├── ingestion/            # provider abstraction + POWER/FIRMS adapters + Huey tasks
│   │   ├── providers/        # base contract, provider adapters/catalogues, cache, rate limit
│   │   ├── tasks.py          # Huey tasks (retry, backoff, idempotency)
│   │   └── main.py           # worker entrypoint (python -m ingestion.main)
│   ├── satellite/  weather/  crop_models/  risk_engine/  advisory/
├── packages/
│   ├── crop_catalogue/       # crop categories + registry (no uncited parameters)
│   ├── shared_types/         # GeoPoint/GeoPolygon (EPSG:4326), provenance types
│   ├── raster_storage/       # StorageBackend contract + local filesystem backend
│   └── api_client/           # typed TS client for the API
├── infrastructure/
│   ├── docker/               # api.Dockerfile, web.Dockerfile
│   └── database/init/        # PostGIS bootstrap SQL
├── docs/                     # ARCHITECTURE, DATA_SOURCES, AGRICULTURAL_MODELS, API, SECURITY
│   ├── adr/                  # ADR-0008..0011: raster, coordinates, queue, schema
│   ├── POWER_INTEGRATION.md  # NASA POWER reference (verified against the live API)
│   ├── FIRMS_INTEGRATION.md  # NASA FIRMS products, fire data, alerts and testing
│   ├── DATABASE_SCHEMA.md    # every table, constraint and index
│   ├── WINDOWS_DEVELOPMENT.md # Windows-native setup and commands (no Docker needed)
│   └── FREE_DATA_POLICY.md   # provider shortlist, quotas, licences
├── tests/
│   ├── integration/          # DB-backed tests (skip without a database)
│   └── end_to_end/           # planned (see README inside)
├── .env.example              # all configuration, documented (never commit .env)
├── .dockerignore             # keeps secrets, venvs and node_modules out of image builds
├── docker-compose.yml        # db (PostGIS) + api + web
├── pyproject.toml            # Python deps, pytest, ruff, mypy
├── requirements.lock         # pinned Python dependency set (uv pip compile, universal)
├── AGENTS.md                 # rules for agents & engineers
└── README.md
```

## Quickstart (local, no Docker)

Prereqs: Python 3.12+, Node 20+ and pnpm 9+, PostgreSQL 14+ with PostGIS
(or use Docker Compose for the database only).

```bash
# 1. Configure
cp .env.example .env               # then edit AGRISIGNAL_DATABASE_URL if needed

# 2. Backend
uv venv .venv --python 3.12        # or: python -m venv .venv
uv pip install -e ".[dev]"         # or: .venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest     # unit tests (no DB needed)

# For an exact, reproducible dependency set instead of the editable install:
#   uv pip install -r requirements.lock

# 3. Database schema (requires the Postgres URL from .env)
cd apps/api
..\..\.venv\Scripts\alembic upgrade head
cd ../..

# 4. Run the API  -> http://localhost:8000/docs
cd apps/api
..\..\.venv\Scripts\python -m uvicorn app.main:app --reload
cd ../..

# 5. Run the ingestion worker (separate process, talks to the DB only)
.\.venv\Scripts\python -m ingestion.main

# 6. Frontend  -> http://localhost:3000
pnpm install
pnpm dev:web
```

### NASA FIRMS live data (optional)

FIRMS needs a free MAP_KEY (sent by email after signing up at
<https://firms.modaps.eosdis.nasa.gov/api/map_key/>). Set it in `.env` as
`AGRISIGNAL_FIRMS_MAP_KEY=...` and run:

```powershell
.\.venv\Scripts\python.exe scripts\firms_live_check.py
```

Full instructions: [docs/FIRMS_INTEGRATION.md](docs/FIRMS_INTEGRATION.md).

**The root `.env` is found from any working directory.** The API resolves it by
walking up from the source tree to the repository root, so the `cd apps/api`
steps above (and Alembic) pick up the same configuration. Real environment
variables always win over `.env` values.

## Docker Compose (db + api + web)

```bash
cp .env.example .env
docker compose up --build
# db: localhost:5432 · api: http://localhost:8000 · web: http://localhost:3000
```

## Documentation

- `docs/ARCHITECTURE.md` — system overview, boundaries, ADRs, what M2 implements
- `docs/adr/` — full ADR records (raster storage, coordinate conventions, task queue, observation schema)
- `docs/POWER_INTEGRATION.md` — NASA POWER adapter: endpoints, verified parameters, provenance, reliability
- `docs/FIRMS_INTEGRATION.md` — NASA FIRMS products, spatial fire detections, alerts and live-test setup
- `docs/DATABASE_SCHEMA.md` — tables, constraints, indexes and the data-quality rules
- `docs/WINDOWS_DEVELOPMENT.md` — Windows-native setup, migrations, worker and test commands
- `docs/DATA_SOURCES.md` — integrated and planned sources, licensing, provenance rules
- `docs/FREE_DATA_POLICY.md` — provider shortlist for M2 with access, quotas, licences
- `docs/AGRICULTURAL_MODELS.md` — phenology, FAO-56, indices, validation rules
- `docs/API.md` — versioning, authentication, error envelope, endpoint catalogue
- `docs/SECURITY.md` — authn/authz, tenancy, secrets, validation
- `AGENTS.md` — coding rules and scientific-integrity requirements
