# Deployment

AgroSat runs as two Vercel projects connected to the same Git repository, with a
hosted PostgreSQL + PostGIS database.

| Vercel project | Root directory | Framework | Purpose |
| --- | --- | --- | --- |
| `agrosat-api` | `agrosat/` | FastAPI (`vercel.json`) | `/api/v1` HTTP surface |
| `agrosat-web` | `agrosat/apps/web` | Next.js | browser UI |

Pushing to `main` triggers a production deployment of both projects.

## API project

- `index.py` (repository root of `agrosat/`) is the Python entrypoint: it adds
  `apps/api`, `workers` and `packages` to `sys.path` and re-exports the FastAPI
  `app`. `pyproject.toml` names it through `[tool.vercel] entrypoint`.
- Dependencies install from `pyproject.toml` via `uv`.
- `.vercelignore` keeps `.venv`, Node modules, tests, docs and `.env` out of
  the upload; `vercel.json` trims the function bundle with `excludeFiles`.
- Required environment variables (production):
  - `AGROSAT_ENV=production`
  - `AGROSAT_DATABASE_URL` — PostgreSQL+PostGIS URL (percent-encode special
    characters in the password; Alembic escapes `%` for configparser)
  - `AGROSAT_AUTH_SECRET` — at least 32 random characters
  - `AGROSAT_CORS_ORIGINS` — JSON array of exact web origins (no `*`)
  - `AGROSAT_FIRMS_MAP_KEY` — optional; needed only for FIRMS ingestion
  - On Vercel the filesystem is read-only except `/tmp`, so point caches and
    raster storage there (`AGROSAT_POWER_CACHE_DIR`, `AGROSAT_FIRMS_CACHE_DIR`,
    `AGROSAT_RASTER_STORAGE_ROOT`).
  - `AGROSAT_DB_POOL_SIZE=2`, `AGROSAT_DB_MAX_OVERFLOW=2` suit serverless
    instances behind a connection pooler.

## Web project

- `NEXT_PUBLIC_API_BASE_URL` is inlined at build time; set it to the API
  production URL (`https://agrosat-api.vercel.app`).

## Database

The schema is Alembic-managed. Run migrations from `apps/api` with
`AGROSAT_DATABASE_URL` pointing at the target database:

```bash
cd apps/api
alembic upgrade head
```

The first migration enables PostGIS and every spatial column uses
`geometry(..., 4326)`.

## Ingestion worker

The Huey ingestion worker is a long-running process, so it is not part of the
Vercel deployment. The API only enqueues jobs into the PostgreSQL-backed queue
created by `ensure_queue_ready`; a worker (`python -m ingestion.main`, or
`--once` to drain and exit) running against the same `AGROSAT_DATABASE_URL`
executes them. Run the worker on a host that supports background processes.
