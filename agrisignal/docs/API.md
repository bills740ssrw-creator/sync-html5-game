# API Design Conventions

Rules for every route under `apps/api/app/api/routes/`. Milestone 1 ships the
health endpoints; these conventions bind all future endpoints.

## 1. Versioning strategy

- **URL-versioned: `/api/v1/...`** (ADR-007). The prefix comes from
  `AGRISIGNAL_API_V1_PREFIX` and is applied to the whole router tree.
- Within `v1`, changes are **additive only**: new optional fields, new
  endpoints, new optional query parameters. Removing or renaming anything is a
  breaking change → new major prefix (`/api/v2`) mounted alongside `v1` for a
  deprecation window.
- Deprecations: response header `Deprecation: true` + `Sunset` date, plus a
  note in `docs/API.md` and the changelog. No silent breaking changes.
- The OpenAPI schema (`/openapi.json`, non-production) is the single source of
  truth; `packages/api_client` will be generated from it.

## 2. Authentication approach

- **Milestone 1: unauthenticated.** Only liveness/readiness exist.
- Planned (M5, docs/SECURITY.md): OAuth2 bearer tokens (JWT) for users,
  tenant-scoped; API keys for machine-to-machine clients; both resolved in a
  FastAPI dependency (`get_current_principal`) so routes never parse headers
  themselves.
- Rate limiting and auth middleware land with the first protected endpoint,
  configured per environment.

## 3. Error handling

- All errors return a **single envelope** (`{ "error": {...} }`) with an
  appropriate HTTP status. Implemented via exception handlers registered in
  `main.py` as soon as the first domain errors exist (M2):

```json
{
  "error": {
    "code": "parcel_not_found",
    "message": "No parcel with id '…' in this workspace.",
    "details": { "parcel_id": "…" },
    "request_id": "uuid"
  }
}
```

- `code` — stable, snake_case, machine-readable; never the raw exception class.
- `message` — safe to display; never leaks internals, stack traces or SQL.
- `details` — optional structured context (validation fields, etc.).
- `request_id` — correlates with structured logs (structlog contextvars).
- Status code discipline: 400 validation, 401 unauthenticated, 403
  unauthorised, 404 unknown resource (never "hidden" 403 for tenant
  isolation), 409 conflict, 422 schema errors (FastAPI default), 500 with
  generic message only.

## 4. Response conventions

- JSON bodies; **snake_case** keys; timestamps **ISO-8601 UTC**
  (`2026-12-14T05:56:37.791464Z`); durations/quantities always carry units in
  the field name (`precipitation_mm`, `duration_h`).
- Lists paginate with `page`, `page_size`, `total` and return
  `{"items": [...], "page": 1, "page_size": 50, "total": 123}`.
- IDs are UUIDv4 strings.
- Every derived value exposed by the API traces back to provenance-complete
  stored data (`shared_types.ObservationMetadata`); the API never computes
  science inline.
- Health semantics: `GET /api/v1/health/live` — 200 iff process serving;
  `GET /api/v1/health/ready` — 200 with per-component status, degrades with
  `{"status": "degraded"}` rather than erroring during outages.
- CORS: allow-list from `AGRISIGNAL_CORS_ORIGINS`; no wildcard in production.
