# AGENTS.md — Project-wide instructions for coding agents and engineers

Scope: everything under `agrisignal/`. Read this file fully before writing or
modifying code here.

## 1. Before you change anything

1. **Inspect existing code first.** Read the relevant module, its tests and
   `docs/ARCHITECTURE.md` before editing. `git log --oneline -- <path>` shows
   recent intent.
2. **Preserve unrelated work.** The repository root also contains prior
   material outside `agrisignal/` (a game project). Never modify or delete
   anything outside `agrisignal/` unless the human explicitly asks.
3. **Non-destructive operations only.** No force pushes, no history rewrites,
   no deleting tests or docs to make a task "pass".
4. Do only the milestone you were asked for. The roadmap lives in
   `docs/ARCHITECTURE.md §7`; do not jump ahead.

## 2. Architecture boundaries (hard rules)

- Modular monolith. No new services, queues or micro-infra without an
  approved ADR.
- Layers: `apps/web` (UI) · `apps/api` (HTTP) · `apps/api/app/services`
  (business logic) · `apps/api/app/db` (persistence) · `workers/*`
  (background) · `packages/*` (shared).
- **Workers talk only through the database.** No worker imports another
  worker's internals.
- **Scientific calculations (`crop_models`, `risk_engine`) must never depend
  on an LLM.** Deterministic, published equations only; LLMs may never
  generate scientific values.
- **AI providers must be interchangeable.** Any AI usage sits behind a
  provider abstraction (ADR-003), is swappable, and is optional at runtime.
- **All external data carries provenance** via
  `packages/shared_types`: source attribution, observation timestamp,
  ingestion timestamp, units, quality. No bare floats from data sources.
- **Coordinates are WGS84 / EPSG:4326.** Use `shared_types.GeoPoint`; never
  pass raw lat/lon pairs through business code. GeoJSON and PostGIS/WKT are
  **longitude-first**; conversions go only through the helpers in
  `packages/shared_types/geo.py` (ADR-009). Never hand-build a coordinate
  string, and add a pinning test for any new conversion.
- **Coverage is not uniform.** Never assume a location has data; check
  coverage metadata and degrade explicitly.
- The web app never accesses the database directly; it uses `api_client`.
- **Task queue: Huey with PostgreSQL storage** (ADR-010). The queue lives in
  the same PostgreSQL instance; no extra broker service. Tasks must be
  idempotent and must not be implemented before M2.
- **Rasters: COG + storage abstraction** (ADR-008). Local filesystem for
  dev/test, object storage in production; PostGIS holds metadata only. Never
  store raster payloads in the database.

## 3. Scientific integrity (non-negotiable)

1. **No fabricated external data.** Never invent API responses, station
   readings or satellite values — not in code, tests, fixtures or docs.
2. **No fabricated science.** Agronomic parameters (base temperatures, Kc
   curves, thresholds) enter the codebase only with a citation in the
   neighbouring documentation or code comment (source + retrieval date).
   Uncited → leave the field nullable and raise instead of guessing.
3. Implement published models (FAO-56, GDD) exactly as specified and pin them
   with regression tests against the publication's worked examples.
4. Model outputs are labelled as model outputs, with inputs and version.

## 4. Coding conventions

Python (3.12+):
- Modules/packages `snake_case`; classes `PascalCase`; constants
  `UPPER_SNAKE`. Tables plural `snake_case`; columns `snake_case`.
- Type hints everywhere; SQLAlchemy 2.0 `Mapped[...]` style; Pydantic v2 for
  boundaries.
- Config only via `AGRISIGNAL_*` environment variables (see `.env.example`);
  no hardcoded keys, URLs-with-credentials or secrets — ever.
- Formatting: ruff (line length 100). Lint: `ruff check .`.

TypeScript/React:
- Strict mode; components in `src/components`; shadcn/ui primitives in
  `src/components/ui`; colours only via design tokens in `globals.css`.
- Client code fetches the API through `@agrisignal/api-client`.

Commits: imperative, scoped to one concern, e.g. `api: add readiness probe`.
Never commit `.env`, secrets or generated artifacts.

## 5. Testing requirements

- **Every bug fix or feature ships with a test** that fails without it.
- Python: pytest. Unit tests must run with no database; DB-dependent tests
  are marked `integration` and skip cleanly when no DB is configured.
- Frontend: Vitest + React Testing Library (`pnpm --filter @agrisignal/web test`).
- Verification before handing work back (run them, don't assume):

```bash
# backend (from agrisignal/, venv active)
ruff check .
pytest
# frontend (from agrisignal/)
pnpm --filter @agrisignal/web lint && pnpm --filter @agrisignal/web test
pnpm --filter @agrisignal/web build
```

## 6. Dependencies

- Verify before adding: maintained, license-compatible, installable in the
  current lockfiles. Explain any new dependency in the milestone report.
- Prefer small, well-maintained, FOSS libraries. Pin with `>=` floors in
  `pyproject.toml`; let lockfiles pin exact versions.
- Python versions are pinned in `requirements.lock` (regenerate with
  `uv pip compile pyproject.toml --all-extras --universal --python-version 3.12
  --output-file requirements.lock`); JS versions in `pnpm-lock.yaml`.

## 7. Documentation

- Public behaviour changes update the relevant doc in `docs/` in the same
  change.
- Honest reporting: if a command failed or was not run, say exactly that.
  Never claim verification that did not happen.
