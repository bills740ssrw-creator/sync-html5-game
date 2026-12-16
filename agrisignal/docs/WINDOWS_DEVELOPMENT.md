# Windows Development

Everything needed to run AgriSignal on a Windows workstation, using
PowerShell. **No container runtime is required** — PostgreSQL and PostGIS are
installed natively, and the Python and Node toolchains run directly on the
machine.

Docker is optional and is only mentioned once, at the end of this document.

All commands are PowerShell and are written to be copied and pasted as-is.
Run them from the `agrisignal` repository root unless a step says otherwise.

## 1. Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Python | **3.12 or newer** | `pyproject.toml` sets `requires-python = ">=3.12"` |
| Node.js | **20 or newer** | Next.js 15 needs a modern Node runtime |
| pnpm | **9 or newer** | the repository pins `pnpm@9.15.9` via `packageManager` |
| PostgreSQL | **16** | with the **PostGIS** extension |

Check what is already installed:

```powershell
python --version
node --version
pnpm --version
psql --version
```

If Python is not on the `PATH`, install it from
<https://www.python.org/downloads/windows/> and tick **"Add python.exe to
PATH"** during setup. If pnpm is missing:

```powershell
corepack enable
corepack prepare pnpm@9.15.9 --activate
```

## 2. PostgreSQL 16 and PostGIS (no container)

### 2.1 The EDB installer

Download the **EDB installer** for PostgreSQL 16 from the
[EDB download page](https://www.enterprisedb.com/downloads/postgres-postgresql-downloads)
(the `Windows x86-64` column). The installer includes the PostgreSQL server,
pgAdmin and StackBuilder.

During the installation wizard:

1. Keep the default installation directory, or choose one without spaces.
2. **Component selection:** leave the PostgreSQL server, command-line tools and
   pgAdmin selected. If the wizard offers a **PostGIS bundle**, select it —
   that installs PostGIS into the same PostgreSQL installation.
3. **Data directory:** the default is fine.
4. **Password:** choose a password for the `postgres` superuser and keep it —
   you need it to create the application role.
5. **Port:** the default `5432` is used by the configuration in `.env.example`.
6. Leave **"Install StackBuilder"** enabled if you want to add PostGIS later.

### 2.2 Adding PostGIS with StackBuilder

If the installer did not offer a PostGIS bundle, add it afterwards:

1. Start **StackBuilder** from the PostgreSQL menu
   (*PostgreSQL → Application Stack Builder*).
2. Select your PostgreSQL 16 installation.
3. Open **Spatial Extensions** and tick **PostGIS** (choose the version that
   matches PostgreSQL 16).
4. Let StackBuilder download and install it.

The alternative is the standalone PostGIS Windows installer for PostgreSQL 16
from the [PostGIS Windows downloads](https://postgis.net/documentation/getting_started/install_windows/released_versions/)
page.

### 2.3 winget

The EDB installer is also published in the Windows package manager. The
package identifier is `PostgreSQL.PostgreSQL.16`:

```powershell
winget install --id PostgreSQL.PostgreSQL.16 --exact
```

`winget` is not available on every Windows edition (notably Windows Server
Core and some LTSC images); when it is missing, use the EDB installer. The
package installs the server only, so PostGIS still has to be added with
StackBuilder afterwards.

### 2.4 Verify the installation

Open a **new** PowerShell window (the installer adds PostgreSQL to the `PATH`
for new sessions) and check:

```powershell
psql --version
```

```powershell
psql -U postgres -c "SELECT PostGIS_Version();"
```

The second command asks for the superuser password and prints the PostGIS
version. If it reports that the extension is not installed for that
connection, create it (the first migration does this too — see §5):

```powershell
psql -U postgres -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

### 2.5 Create the application role and database

The application never uses the `postgres` superuser. Create a dedicated role
and database instead:

```powershell
psql -U postgres -c "CREATE ROLE agrisignal WITH LOGIN PASSWORD 'agrisignal' CREATEDB;"
```

```powershell
psql -U postgres -c "CREATE DATABASE agrisignal OWNER agrisignal;"
```

> The password above is the **local development default** that matches
> `.env.example`. Change it for anything that is not a developer laptop, and
> never reuse it in production — the API refuses to start in production mode
> with this default.

The first migration runs `CREATE EXTENSION IF NOT EXISTS postgis;`. Creating an
extension normally requires superuser rights unless the extension is marked
*trusted* in its control file, so enable PostGIS in the `agrisignal` database
once as the `postgres` superuser before migrating:

```powershell
psql -U postgres -d agrisignal -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

With the extension already present, the `IF NOT EXISTS` clause in the
migration is a no-op and the migration runs as the `agrisignal` role without
superuser rights.

## 3. Python environment

All Python packages (the API, the workers and the first-party packages) share
one environment and one dependency set.

From the repository root:

```powershell
cd C:\path\to\agrisignal
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If the virtual environment was created with `uv` it may have no `pip` bundled.
Either add it:

```powershell
python -m ensurepip --upgrade
```

or install with `uv` instead (it is available as `.\.venv\Scripts\uv.exe`):

```powershell
.\.venv\Scripts\uv.exe pip install -e ".[dev]"
```

or, with `uv` on the `PATH`:

```powershell
uv pip install -e ".[dev]"
```

Confirm the installation:

```powershell
python --version
python -c "import fastapi, sqlalchemy, huey, httpx; print('imports ok')"
```

The repository's own environment was built with `uv` and runs Python 3.12.13;
`uv` 0.13.x is available inside it as `.\.venv\Scripts\uv.exe`.

### 3.1 Reproducible dependency set

`requirements.lock` pins the exact versions for Python 3.12 on every
platform. Regenerate it after changing `pyproject.toml`:

```powershell
uv pip compile pyproject.toml --all-extras --universal --python-version 3.12 --output-file requirements.lock
```

Install from the lockfile instead of the editable install when you want an
exact, reproducible environment:

```powershell
uv pip install -r requirements.lock
```

## 4. Configuration

Copy the example configuration and edit it:

```powershell
Copy-Item .env.example .env
```

`.env.example` is the **authoritative list** of configuration variables. The
settings themselves are defined in `apps/api/app/core/config.py`, which reads
every variable with the `AGRISIGNAL_` prefix from the environment, and from
the `.env` file at the repository root — the root file is found from any
working directory, so the `cd apps\api` steps below still pick it up.

The variables that matter for this milestone:

| Variable | Purpose |
| --- | --- |
| `AGRISIGNAL_ENV` | `development` \| `test` \| `production` |
| `AGRISIGNAL_DEBUG` | FastAPI debug mode |
| `AGRISIGNAL_LOG_LEVEL` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` \| `CRITICAL` |
| `AGRISIGNAL_API_V1_PREFIX` | the API prefix, `/api/v1` by default |
| `AGRISIGNAL_CORS_ORIGINS` | JSON list of allowed origins |
| `AGRISIGNAL_DATABASE_URL` | `postgresql+psycopg://agrisignal:agrisignal@localhost:5432/agrisignal` |
| `AGRISIGNAL_AUTH_SECRET` | signing key for the HS256 access tokens |
| `AGRISIGNAL_AUTH_ALGORITHM` | `HS256` |
| `AGRISIGNAL_AUTH_TOKEN_TTL_MINUTES` | token lifetime, `1440` (24 h) by default |
| `AGRISIGNAL_POWER_BASE_URL` | `https://power.larc.nasa.gov` |
| `AGRISIGNAL_POWER_COMMUNITY` | `AG` (agricultural community) |
| `AGRISIGNAL_POWER_TIMEOUT_SECONDS` | HTTP timeout, `30` |
| `AGRISIGNAL_POWER_MAX_RETRIES` | retry attempts, `3` |
| `AGRISIGNAL_POWER_BACKOFF_BASE_SECONDS` | exponential backoff base, `1` |
| `AGRISIGNAL_POWER_RATE_LIMIT_PER_SECOND` | client-side rate limit, `0.5` |
| `AGRISIGNAL_POWER_CACHE_TTL_SECONDS` | response-cache lifetime, `3600` |
| `AGRISIGNAL_POWER_CACHE_DIR` | on-disk response cache, `var/cache/power` |
| `AGRISIGNAL_POWER_USER_AGENT` | `User-Agent` header sent to POWER |
| `AGRISIGNAL_RASTER_STORAGE_BACKEND` | `local` \| `object` |
| `AGRISIGNAL_RASTER_STORAGE_ROOT` | root directory of the local backend, `var/raster` |
| `NEXT_PUBLIC_API_BASE_URL` | build-time API base URL used by the web app |

**Secrets are never committed.** `.env` is in `.gitignore`; only `.env.example`
is tracked. Two rules are enforced by the application itself when
`AGRISIGNAL_ENV=production`:

- `AGRISIGNAL_AUTH_SECRET` **must** be set to a strong random value. The
  application refuses to start while it is unset or still the development
  default `dev-insecure-change-me`. Generate one with:

  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- the database password in `AGRISIGNAL_DATABASE_URL` must not be empty, the
  development default (`agrisignal`) or equal to the user name.

Outside production a missing `AGRISIGNAL_AUTH_SECRET` is replaced by an
ephemeral development key, so local work never needs configuration — but the
tokens then stop validating when the process restarts.

## 5. Database setup

Apply the migrations from the `apps/api` directory, where `alembic.ini` lives:

```powershell
cd apps\api
..\..\.venv\Scripts\alembic.exe upgrade head
cd ..\..
```

The Alembic environment reads the URL from `AGRISIGNAL_DATABASE_URL` (it is
**not** stored in `alembic.ini`). The first migration runs
`CREATE EXTENSION IF NOT EXISTS postgis;`, so PostGIS must be installed on the
server before migrating.

Check the result — the schema has **20 tables** after the M2.3 fire migration:

```powershell
psql -U agrisignal -d agrisignal -c "\dt"
```

To review the SQL without touching a database:

```powershell
cd apps\api
..\..\.venv\Scripts\alembic.exe upgrade head --sql
cd ..\..
```

## 6. Run the API

From `apps/api` (the module path is `app.main:app` because the package lives
in `apps/api/app`):

```powershell
cd apps\api
..\..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The API is then available on <http://localhost:8000>, with the interactive
docs at <http://localhost:8000/docs>.

Health endpoints:

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/health/live
```

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/health/ready
```

`live` reports that the process is up; `ready` additionally checks the
database and degrades with a clear message when the database is not
configured or not reachable.

## 7. Run the ingestion worker

The worker is a **separate process** that consumes the Huey queue from the
same PostgreSQL instance (ADR-0010). From the repository root:

```powershell
.\.venv\Scripts\python.exe -m ingestion.main
```

The worker creates the queue tables if they are missing, then executes queued
ingestion jobs: it fetches the field centroid, calls the NASA POWER adapter,
and writes the observations, provenance and coverage rows into the database.
It talks to the outside world only through the provider adapters and to the
application only through the database.

Useful flags:

```powershell
.\.venv\Scripts\python.exe -m ingestion.main --check
```

`--check` verifies the queue connection and exits — use it to confirm that
`AGRISIGNAL_DATABASE_URL` is set and the database is reachable.

```powershell
.\.venv\Scripts\python.exe -m ingestion.main --once
```

`--once` starts the worker, processes the queued jobs and stops.

Request an ingestion job over HTTP (the endpoint needs a bearer token):

```powershell
$headers = @{ Authorization = "Bearer $accessToken" }
$body = @{
  field_id = "<field uuid>"
  start_date = "2024-01-01"
  end_date = "2024-01-31"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/ingestion/power -Headers $headers -ContentType "application/json" -Body $body
```

The call returns `202 Accepted` with the job; poll
`GET /api/v1/ingestion/jobs/{job_id}` for the result.

## 8. Run the frontend

Run the pnpm commands **from the `agrisignal` directory** (the directory that
contains `pnpm-workspace.yaml`). pnpm detects the workspace root by walking up
the directory tree, so a pnpm workspace further up (for example one in the
user's home directory) takes over the detection and the commands fail with
confusing errors about unknown scripts or missing workspace packages. The same
effect is why `apps/web/next.config.ts` pins `outputFileTracingRoot` to the
repository root — without it, Next.js traces files against the unrelated
ancestor lockfile.

```powershell
cd C:\path\to\agrisignal
pnpm install
pnpm dev:web
```

`pnpm dev:web` runs the Next.js development server from `apps/web`; it is
available on <http://localhost:3000>. The equivalent explicit form is:

```powershell
pnpm --filter @agrisignal/web dev
```

Do **not** add `output: "standalone"` to `apps/web/next.config.ts` on
Windows: the standalone output traces files into `node_modules` symlinks,
which needs Windows Developer Mode or administrator rights and fails a local
Windows build with a permission error. The repository deliberately leaves the
option unset (see the comment in `next.config.ts`); use the default output for
local development.

## 9. Tests and checks

From the repository root, with the virtual environment active:

```powershell
ruff check .
```

```powershell
python -m pytest
```

```powershell
mypy apps/api/app workers/ingestion packages
```

The frontend checks:

```powershell
pnpm --filter @agrisignal/web lint
pnpm --filter @agrisignal/web test
pnpm --filter @agrisignal/web build
```

`pnpm --filter @agrisignal/web test` runs Vitest; `pnpm --filter
@agrisignal/web build` runs the Next.js production build.

### 9.1 Database-dependent tests

The unit tests run **without** a database. Tests that need one are marked
`integration` and **skip cleanly** when no database is configured or
reachable, so `pytest` stays green on a machine without PostgreSQL.

Run only the database-backed tests once PostgreSQL is set up:

```powershell
python -m pytest -m integration
```

### 9.2 Live provider tests

The NASA POWER tests are opt-in and skipped by default:

```powershell
$env:AGRISIGNAL_RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest workers\ingestion\tests\test_power_live.py -v
```

The test skips itself when the service is unreachable. Clear the variable
again afterwards to keep the opt-in behaviour:

```powershell
Remove-Item Env:\AGRISIGNAL_RUN_LIVE_TESTS
```

## 10. Troubleshooting

### "running scripts is disabled on this system" (Activate.ps1)

PowerShell blocks the activation script by default. Either allow it for the
current user, or skip activation and call the interpreter directly:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

### `psql` is not recognised

`psql.exe` is installed in `C:\Program Files\PostgreSQL\16\bin`. Either open a
**new** PowerShell window (the installer updates the `PATH` for new sessions)
or add it for the current session:

```powershell
$env:Path += ";C:\Program Files\PostgreSQL\16\bin"
```

### Port 5432 is already in use

Another PostgreSQL instance (or a leftover service) holds the port. Either
stop it, or give the new instance another port and mirror it in
`AGRISIGNAL_DATABASE_URL`:

```powershell
Get-NetTCPConnection -LocalPort 5432 -State Listen
```

### PostGIS extension is missing

The migration fails with `extension "postgis" is not available`. Install
PostGIS through StackBuilder (see §2.2) or the standalone PostGIS installer,
then check:

```powershell
psql -U postgres -c "SELECT PostGIS_Version();"
```

### Alembic: "url not configured"

`apps/api/migrations/env.py` reads the URL from `AGRISIGNAL_DATABASE_URL`, not
from `alembic.ini`. Copy `.env.example` to `.env`, check the variable, and run
Alembic from `apps/api`:

```powershell
$env:AGRISIGNAL_DATABASE_URL
cd apps\api
..\..\.venv\Scripts\alembic.exe upgrade head
```

### The worker exits with "queue unavailable"

`AGRISIGNAL_DATABASE_URL` is missing or the database cannot be reached. The
Huey queue lives in the same PostgreSQL instance as the application — there is
no separate broker to start. Verify with:

```powershell
.\.venv\Scripts\python.exe -m ingestion.main --check
```

### pnpm: "Command 'dev' not found"

The root `package.json` defines `dev:web`, not `dev`. Use `pnpm dev:web` from
the repository root or `pnpm dev` from `apps/web`. If pnpm reports a
workspace it does not recognise, make sure you are in the `agrisignal`
directory that contains `pnpm-workspace.yaml`.

### The web build fails with a symlink permission error

Remove `output: "standalone"` from the Next.js configuration — it is not
usable on Windows (§8), and the repository already leaves it unset.

## 11. Optional: containerised database

If you prefer not to install PostgreSQL natively, a container runtime can
provide the database alone while the application still runs on the host. This
is optional — nothing in this guide depends on it.
