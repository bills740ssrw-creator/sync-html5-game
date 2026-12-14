# AgriSignal

Global agricultural intelligence and early-warning platform: satellite
observations, meteorological data and agricultural models turned into
actionable, understandable recommendations for farmers.

**Status: Milestone 1 — engineering foundation.** The backend and frontend
skeletons run, tests pass, and the structure below is in place. Agronomic
data, ingestion and models are deliberately **not** implemented yet (see
`docs/AGRICULTURAL_MODELS.md` for why).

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
├── workers/                  # background modules (same runtime; see workers/README.md)
│   ├── ingestion/  satellite/  weather/  crop_models/  risk_engine/  advisory/
├── packages/
│   ├── crop_catalogue/       # crop categories + registry (no uncited parameters)
│   ├── shared_types/         # GeoPoint (EPSG:4326), provenance types
│   └── api_client/           # typed TS client for the API
├── infrastructure/
│   ├── docker/               # api.Dockerfile, web.Dockerfile
│   └── database/init/        # PostGIS bootstrap SQL
├── docs/                     # ARCHITECTURE, DATA_SOURCES, AGRICULTURAL_MODELS, API, SECURITY
├── tests/
│   ├── integration/          # DB-backed tests (skip without a database)
│   └── end_to_end/           # planned (see README inside)
├── .env.example              # all configuration, documented
├── docker-compose.yml        # db (PostGIS) + api + web
├── pyproject.toml            # Python deps, pytest, ruff, mypy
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

# 3. Database schema (requires the Postgres URL from .env)
cd apps/api
..\..\.venv\Scripts\alembic upgrade head
cd ../..

# 4. Run the API  -> http://localhost:8000/docs
cd apps/api
..\..\.venv\Scripts\python -m uvicorn app.main:app --reload
cd ../..

# 5. Frontend  -> http://localhost:3000
pnpm install
pnpm dev:web
```

## Docker Compose (db + api + web)

```bash
cp .env.example .env
docker compose up --build
# db: localhost:5432 · api: http://localhost:8000 · web: http://localhost:3000
```

## Documentation

- `docs/ARCHITECTURE.md` — system overview, boundaries, ADRs
- `docs/DATA_SOURCES.md` — NASA/Copernicus plans, licensing, provenance rules
- `docs/AGRICULTURAL_MODELS.md` — phenology, FAO-56, indices, validation rules
- `docs/API.md` — versioning, auth plan, error envelope, conventions
- `docs/SECURITY.md` — authn/authz, tenancy, secrets, validation
- `AGENTS.md` — coding rules and scientific-integrity requirements
