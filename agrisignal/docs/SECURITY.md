# Security

Security posture for Milestone 1 (foundation) and the binding direction for
later milestones. This file is part of Definition-of-Done for auth-related
work.

## 1. Authentication (planned M5)

- **Users**: OAuth2 password flow issuing short-lived JWT access tokens +
  refresh tokens; passwords hashed with argon2id (never MD5/SHA/bcrypt-low).
- **Machine clients**: tenant-scoped API keys (prefix `agri_`, hashed at rest,
  displayed once), revocable, least privilege.
- **Provider access** (NASA/Copernicus credentials) never reaches the browser;
  ingestion workers hold provider tokens server-side only.
- No auth exists in Milestone 1 — only health endpoints, and this is stated
  openly rather than implied.

## 2. Authorization

- Roles: `farmer` < `agronomist` < `org_admin` < `platform_admin`.
- All authorization is **tenant-scoped**: a request may only touch rows whose
  `tenant_id` matches the principal, enforced in the data layer (§3) and
  re-checked in services. Frontend checks are UX only, never a boundary.
- Deny by default; unknown role → deny; expired/revoked principal → 401.

## 3. Multi-tenant isolation

- Every tenant-owned table carries `tenant_id` (FK) — enforced by migration
  review checklist.
- **Postgres Row-Level Security** as the backstop: sessions
  `SET app.tenant_id` after authentication; policies restrict by it. The
  application-level scoping is still required (defence in depth).
- Unknown-tenant IDs return 404 (not 403) to avoid existence leaks.
- Isolation tests are part of M5 acceptance: cross-tenant read/write attempts
  must fail in integration tests.

## 4. Secrets management

- **No secrets in code, tests, fixtures or docs. Ever.** Configuration comes
  from `AGRISIGNAL_*` environment variables (see `.env.example`).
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
- Rate limiting on auth and write endpoints when they exist.

## 7. Data protection

- Farmer data is sensitive: least-privilege DB roles (app user ≠ migration
  user ≠ owner), no production data in dev environments or test fixtures.
- Backups: encrypted, tested restores — required before any real farm data is
  accepted (pre-launch gate, documented in the launch checklist).
- Retention & deletion: account deletion removes/anonymises tenant data;
  satellite-derived aggregates may be retained per policy — to be finalised in
  the privacy milestone.
