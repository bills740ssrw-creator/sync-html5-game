# API Design Conventions

Rules for every route under `apps/api/app/api/routes/`. Milestone 1 shipped the
health endpoints; Milestone 2 added the versioned `/api/v1` resource tree
described in §5. These conventions bind all present and future endpoints.

## 1. Versioning strategy

- **URL-versioned: `/api/v1/...`** (ADR-007). The prefix comes from
  `AGROSAT_API_V1_PREFIX` and is applied to the whole router tree.
- Within `v1`, changes are **additive only**: new optional fields, new
  endpoints, new optional query parameters. Removing or renaming anything is a
  breaking change → new major prefix (`/api/v2`) mounted alongside `v1` for a
  deprecation window.
- Deprecations: response header `Deprecation: true` + `Sunset` date, plus a
  note in `docs/API.md` and the changelog. No silent breaking changes.
- The OpenAPI schema (`/openapi.json`, non-production) is the single source of
  truth; `packages/api_client` will be generated from it.

## 2. Authentication approach

- **Implemented in Milestone 2:** `POST /auth/register`, `POST /auth/login`
  and `GET /auth/me`.
- Passwords are hashed with **Argon2id** (`argon2-cffi`). Plaintext passwords
  are never stored, logged or returned; the hash is stored with its parameters
  so it can be re-hashed when the cost factors change.
- A successful login returns a signed **HS256 JWT** (`access_token`,
  `token_type`, `expires_at`, `user`). The token subject is the user id; the
  signing key comes from `AGROSAT_AUTH_SECRET` and the lifetime from
  `AGROSAT_AUTH_TOKEN_TTL_MINUTES`. In production the app refuses to start
  while the secret is missing or still the development default.
- Protected routes read the token through the `get_current_user` dependency, so
  no route parses the `Authorization` header itself. Missing, malformed,
  expired or wrongly signed credentials all answer `401` with a deliberately
  generic message — the API never states *why* a token failed.
- Login bodies are **JSON**, not form-encoded, so no multipart dependency is
  needed.
- Planned later: API keys for machine-to-machine clients, tenant-scoped
  principals and RLS-based isolation (docs/SECURITY.md). Rate limiting and
  auth middleware land with the first public deployment.

## 3. Error handling

- All errors return a **single envelope** (`{ "error": {...} }`) with an
  appropriate HTTP status. Implemented in `app/api/error_handlers.py`:

```json
{
  "error": {
    "code": "farm_not_found",
    "message": "No farm with id '…' is available to this account.",
    "details": { "farm_id": "…" }
  }
}
```

- `code` — stable, snake_case, machine-readable; never the raw exception class.
- `message` — safe to display; never leaks internals, stack traces or SQL.
- `details` — optional structured context (validation fields, etc.).
- Status code discipline: 400 validation, 401 unauthenticated, 403
  unauthorised, 404 unknown resource, 409 conflict, 422 schema errors, 429
  rate limited (`rate_limited`), 503 backend dependency down
  (`service_unavailable`), 500 with generic message only.
- Backend dependency outages answer `503 service_unavailable` in the same
  envelope — a dead database never surfaces as a bare `500`.
- `/auth/login` and `/auth/register` are rate limited per client
  (defaults: 10 and 5 attempts/minute; `AGROSAT_AUTH_LOGIN_RATE_LIMIT_PER_MINUTE`
  and `AGROSAT_AUTH_REGISTER_RATE_LIMIT_PER_MINUTE`).
- **Isolation is expressed as 404, never 403.** A request for another user's
  farm, field, crop cycle, observation or ingestion job answers `404`; using
  `403` would confirm that the resource exists.
- Service errors are raised as typed exceptions (`app/core/errors.py`:
  `ValidationError`, `UnauthorizedError`, `ForbiddenError`, `NotFoundError`,
  `ConflictError`) and translated by the handlers — routes never build error
  bodies by hand.

## 4. Response conventions

- JSON bodies; **snake_case** keys; timestamps **ISO-8601 UTC**
  (`2026-12-14T05:56:37.791464Z`); durations/quantities always carry units in
  the field name (`precipitation_mm`, `duration_h`).
- Lists paginate with a stable `limit`/`offset` envelope:

```json
{ "items": [...], "total": 123, "limit": 50, "offset": 0 }
```

  `limit` defaults to 50 and is capped at 200; `offset` must not be negative.
- IDs are UUIDv4 strings.
- Every derived value exposed by the API traces back to provenance-complete
  stored data (`shared_types.ObservationMetadata`); the API never computes
  science inline.
- Health semantics: `GET /api/v1/health/live` — 200 iff process serving;
  `GET /api/v1/health/ready` — 200 with per-component status, degrades with
  `{"status": "degraded"}` rather than erroring during outages.
- CORS: allow-list from `AGROSAT_CORS_ORIGINS`; no wildcard in production.

## 5. Endpoint catalogue (`/api/v1`)

| Method & path | Auth | Purpose |
| --- | --- | --- |
| `GET /health/live`, `GET /health/ready` | no | liveness / readiness probes |
| `POST /auth/register` | no | create an account, returns a token |
| `POST /auth/login` | no | exchange credentials for a token |
| `GET /auth/me` | bearer | the authenticated user |
| `POST /farms` | bearer | create a farm |
| `GET /farms` | bearer | list the caller's farms (paginated) |
| `GET /farms/{farm_id}` | bearer | read one farm |
| `PATCH /farms/{farm_id}` | bearer | update one farm |
| `DELETE /farms/{farm_id}` | bearer | delete one farm |
| `POST /farms/{farm_id}/fields` | bearer | add a field (boundary geometry) |
| `GET /farms/{farm_id}/fields` | bearer | list the farm's fields |
| `GET /fields/{field_id}` | bearer | read one field |
| `POST /fields/{field_id}/crop-cycles` | bearer | declare a crop cycle |
| `GET /fields/{field_id}/crop-cycles` | bearer | list the field's crop cycles |
| `GET /datasets` | bearer | list known datasets |
| `GET /datasets/{dataset_id}` | bearer | read one dataset |
| `GET /observations` | bearer | query observations (dataset, field, variable, time range) |
| `GET /fields/{field_id}/observations` | bearer | observations of one field |
| `GET /coverage` | bearer | query coverage records |
| `GET /datasets/{dataset_id}/coverage` | bearer | coverage of one dataset |
| `POST /ingestion/power` | bearer | request NASA POWER daily data (202 Accepted) |
| `POST /ingestion/firms` | bearer | request FIRMS detections around a field (202 Accepted) |
| `GET /ingestion/jobs/{job_id}` | bearer | job status and attempts |
| `GET /fires` | bearer | paginated detections with bounded geographic/product/time filters |
| `GET /fires/{detection_id}` | bearer | detection detail and redacted provenance |
| `GET /farms/{farm_id}/fires` | bearer | detections near a caller-owned farm, with distances |
| `GET /fire-alerts` | bearer | paginated fire-proximity alerts for the caller's farms |
| `GET /farms/{farm_id}/fire-alerts` | bearer | fire-proximity alerts for one caller-owned farm |

Ownership rules:

- Farms, fields and crop cycles are owned resources; every read is filtered
  by owner in SQL, not checked afterwards.
- Observations without a field (dataset-level reference series) are visible to
  every authenticated user; observations attached to a field are visible only
  to that field's owner.
- Datasets and coverage are catalogue data and are readable by any
  authenticated user.
- FIRMS detections are public scientific data, so the bounded detection list
  and detail are readable by any authenticated user. Farm-nearby detections and
  all fire alerts are owner-scoped; another user's farm answers `404`.

## 6. Coordinates

Geometry crosses the API boundary as **GeoJSON, longitude-first**
(ADR-009): `{"type": "Polygon", "coordinates": [[[lon, lat], ...]]}`. The
helpers in `packages/shared_types/geo.py` are the only place where GeoJSON and
PostGIS WKT are converted, and every conversion is pinned by a test. A
geometry without an SRID is rejected; the stored SRID is always
**EPSG:4326 (WGS84)**.

## 7. Ingestion requests

`POST /ingestion/power` accepts `field_id`, `start_date`, `end_date` and an
optional list of NASA POWER parameter codes. It creates an ingestion job with a
deterministic idempotency key (the same request never creates a second job),
commits it and enqueues the Huey task; the response is `202 Accepted` with the
job record. An identical request that reuses an existing job returns that job
and does **not** enqueue the task again, so a completed or running ingestion is
never repeated by a duplicate POST. `GET /ingestion/jobs/{job_id}` reports the
job status, its attempt history and the error detail of a failed attempt.
Parameter codes are validated against the provider catalogue before the request
is accepted.

`POST /ingestion/firms` accepts `field_id`, ISO `start_date`/`end_date`, an
optional FIRMS `product` (default `AGROSAT_FIRMS_DEFAULT_PRODUCT`) and `radius_km` (default 25,
maximum 500). The window is limited to five days, the FIRMS service maximum.
A newly created job enqueues the independent `ingest_firms_area` Huey task and
returns `202`; a duplicate request returns the existing job without enqueueing
it again.

Fire reads are paginated. `GET /fires` accepts `west`, `south`, `east`, `north`
as one complete bbox (at most 10 degrees per axis), plus `product`,
`min_confidence` (`low|nominal|high`), `start` and `end`.
`GET /farms/{farm_id}/fires` accepts `radius_km` up to 500 and returns distance
in metres and kilometres plus `inside_field`. Alert lists accept
`status=active|expired|acknowledged`.

A fire detection is a satellite pixel classified as fire, not a perimeter or a
verified farm fire. Alert evidence records proximity, confidence, distance,
freshness and triggering detections only. Product semantics, examples and test
instructions are in [FIRMS_INTEGRATION.md](FIRMS_INTEGRATION.md).
