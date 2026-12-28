# Security

Security posture as of Milestone 2 and the binding direction for later
milestones. This file is part of Definition-of-Done for auth-related work.

## 1. Authentication (implemented in Milestone 2)

- **Users**: `POST /api/v1/auth/register` and `POST /api/v1/auth/login` issue a
  signed **HS256 JWT** access token; `GET /api/v1/auth/me` returns the
  authenticated user. Passwords are hashed with **Argon2id**
  (`argon2-cffi`) — never MD5/SHA/bcrypt-low — and the plaintext is never
  stored, logged or returned. The signing key comes from
  `AGROSAT_AUTH_SECRET`; in production the API refuses to start while it is
  missing or still the development default. Outside production, an unset
  secret falls back to a per-process random key (so tokens stop validating on
  restart) and the published placeholder is ignored. The token lifetime is
  `AGROSAT_AUTH_TOKEN_TTL_MINUTES`; tokens must carry `exp`, `sub` and
  `typ=access`, and any token missing those claims is rejected with `401`.
- Authentication failures are deliberately uniform: a missing, malformed,
  expired or wrongly signed token all answer `401` with the same generic
  message, so the API never discloses whether an account exists.
- **Still planned:** OAuth2 password flow with refresh tokens, and
  tenant-scoped API keys (prefix `agri_`, hashed at rest, displayed once,
  revocable, least privilege) for machine clients.
- **Provider access** (NASA/Copernicus credentials) never reaches the browser;
  ingestion workers hold provider tokens server-side only. NASA POWER needs no
  credential at all.

## 2. Authorization

- Roles (planned): `farmer` < `agronomist` < `org_admin` < `platform_admin`.
- **Implemented now:** ownership isolation. A farm, field, crop cycle,
  observation or ingestion job is only reachable through its owner; the
  constraint is part of the SQL statement, not a check performed afterwards
  (`apps/api/app/db/repositories/`, pinned by `apps/api/tests/test_ownership.py`).
- A resource belonging to somebody else answers **404, not 403**, so the API
  never confirms that it exists.
- Catalogue data (datasets, coverage) is readable by any authenticated user;
  it contains no private farm data.
- Deny by default; unknown role → deny; expired/revoked principal → 401.

## 3. Multi-tenant isolation

- **Current model (Milestone 2): owner-scoped rows.** Farms, fields, crop
  cycles and field observations are owned by a user; the owner filter lives in
  the query itself.
- Every tenant-owned table carries `tenant_id` (FK) — enforced by migration
  review checklist (planned with the multi-tenant milestone).
- **Postgres Row-Level Security** as the backstop: sessions
  `SET app.tenant_id` after authentication; policies restrict by it. The
  application-level scoping is still required (defence in depth).
- Unknown-tenant IDs return 404 (not 403) to avoid existence leaks.
- Isolation tests are part of M5 acceptance: cross-tenant read/write attempts
  must fail in integration tests. The owner-scoped equivalent already ships as
  unit tests (`apps/api/tests/test_ownership.py`) and as a database test
  (`tests/integration/test_database_integration.py`).

## 4. Secrets management

- **No secrets in code, tests, fixtures or docs. Ever.** Configuration comes
  from `AGROSAT_*` environment variables (see `.env.example`).
- `.env` is gitignored; only `.env.example` (placeholders) is committed.
- Production: platform secret manager (or Docker secrets); secrets never in
  image layers or Compose files; rotation runbook documented before first
  production deployment.
- Logs must never contain tokens, passwords, or credentials — structlog
  processors redact by default once auth exists.

## 5. Input validation

- **Everything crossing a boundary is validated**: HTTP via Pydantic schemas,
  provider payloads via explicit normalisers, config via `Settings`.
- SQL only through SQLAlchemy ORM/expressions or fully parameterised `text()`
  — string-interpolated SQL is a review-reject.
- Coordinates via `shared_types.GeoPoint` (bounded WGS84) — raw lat/lon pairs
  are not passed through business code.
- File uploads (later): type + size allow-lists, stored outside web roots,
  scanned before processing.
- Output encoding handled by React; no `dangerouslySetInnerHTML` without a
  documented sanitisation decision.

## 6. Transport & runtime hardening

- TLS everywhere in production (terminate at the edge; HSTS at the proxy).
- Docker: non-root user in images (to add with the first image hardening pass;
  current Dockerfiles are dev-grade), pinned base image tags, no `:latest`.
- Dependency hygiene: lockfiles committed; `pnpm audit` / `pip audit` in CI
  (planned with CI milestone); new dependencies justified in AGENTS.md terms.
- Rate limiting on auth endpoints: fixed-window per-client counters on
  `/auth/login` (10/min) and `/auth/register` (5/min), configurable via
  `AGROSAT_AUTH_LOGIN_RATE_LIMIT_PER_MINUTE` and
  `AGROSAT_AUTH_REGISTER_RATE_LIMIT_PER_MINUTE`; over-limit requests answer
  `429 rate_limited`. The counter is in-process (fine behind a single
  worker); a multi-worker or multi-instance deployment needs a shared store
  behind `app.core.rate_limit.RateLimiter`. Write endpoints beyond auth are
  not yet throttled.

## 7. Data protection

- Farmer data is sensitive: least-privilege DB roles (app user ≠ migration
  user ≠ owner), no production data in dev environments or test fixtures.
- Backups: encrypted, tested restores — required before any real farm data is
  accepted (pre-launch gate, documented in the launch checklist).
- Retention & deletion: account deletion removes/anonymises tenant data;
  satellite-derived aggregates may be retained per policy — to be finalised in
  the privacy milestone.
