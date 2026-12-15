# ADR-0010: Task queue — Huey with PostgreSQL storage

- **Status:** Accepted
- **Date:** 2026-12-15
- **Scope:** Background processing for ingestion, models, risk and advisories.

## Context

The modular monolith (ADR-001) needs background processing: scheduled provider
pulls, periodic model runs, retryable failures, and a way to see what is
running. Constraints:

- **Reuse the existing PostgreSQL** instance — no extra service to operate.
- No paid dependency; permissive licence.
- Simple enough that a solo engineer can reason about it; not a distributed
  platform we do not need.
- Must not force a second database driver into the project.
- Must support scheduled/recurring work, retries with backoff, and job
  observability.

**ARQ was explicitly excluded** by the task owner: it is in maintenance-only
mode, so new features and security fixes are not expected.

## Decision

**Use Huey (3.x) with its PostgreSQL storage backend**, hosted in the same
PostgreSQL database as the rest of the platform.

Verified facts about the selected version (Huey 3.5.5, inspected in this
repository's virtualenv, not assumed):

- `huey.storage.PostgresStorage(name=..., dsn=..., table_prefix='huey',
  create_tables=True, **connection_params)` — the PostgreSQL backend lives in
  `huey.storage`, **not** in `huey.contrib`.
- The distribution declares the extra `postgres` → **`psycopg>=3.2`**, i.e. the
  **same psycopg 3 driver** already used by SQLAlchemy (no psycopg2, no second
  driver, no second database).
- `huey.contrib.sql_huey` (the other SQL option) depends on **peewee** — a
  second ORM — so it is rejected.
- Scheduling API: `@crontab(...)` decorator, `PeriodicTask` with
  `eta`, `retries`, `retry_delay`, `retry_backoff`, `priority`, `expires`,
  `timeout`, `on_complete`, `on_error`.
- `Huey(..., results=True, utc=True, storage_class=..., **storage_kwargs)`.
- Signals available for observability: `SIGNAL_ENQUEUED`, `SIGNAL_EXECUTING`,
  `SIGNAL_COMPLETE`, `SIGNAL_ERROR`, `SIGNAL_RETRYING`, `SIGNAL_TIMEOUT`,
  `SIGNAL_EXPIRED`, `SIGNAL_CANCELED`, `SIGNAL_REVOKED`, `SIGNAL_LOCKED`,
  `SIGNAL_SCHEDULED`, `SIGNAL_RATE_LIMITED`.

### Worker lifecycle

1. The API process and each worker process are separate processes of the same
   image/runtime (modular monolith — see ADR-001).
2. A worker process constructs one `Huey` instance with
   `storage_class=PostgresStorage` and the shared `AGRISIGNAL_DATABASE_URL`.
3. `huey_consumer.py` runs the consumer loop (`immediate=False` for the
   consumer; `immediate=True` only in tests).
4. On startup the worker verifies DB connectivity and logs its configuration
   (queue name, storage table prefix) before accepting work.
5. Shutdown: stop accepting new tasks, let the in-flight task finish or time
   out, then close the consumer cleanly.

### Scheduled and recurring tasks

- **Recurring** provider pulls use `PeriodicTask` scheduled by `eta` with an
  interval appropriate to the provider's own cadence (never faster than the
  provider publishes updates).
- **Clock-time** work (e.g. a daily advisory run at 06:00 UTC) uses the
  `@crontab` decorator; Huey schedules in UTC (`utc=True`), matching the
  platform's UTC-only internal convention.
- **One-off catch-up** work (e.g. backfill a missing month) is enqueued as a
  normal task with an explicit `eta`.
- Tasks are namespaced by worker (`weather.ingest`, `satellite.ingest`,
  `crop_models.run`, `risk_engine.evaluate`, `advisory.compose`) so the queue
  can be inspected per domain.

### Retry and backoff policy

- Default: **3 attempts**, `retry_delay=60` seconds, `retry_backoff=2`
  (exponential: 60 s → 120 s → 240 s).
- **Not** retried: authentication/authorisation failures (invalid or expired
  provider credentials), malformed provider responses that will not change on
  retry, and schema/validation errors in our own payload handling — these
  fail immediately and alert.
- **Retried**: network timeouts, provider 5xx/429 responses (honouring
  `Retry-After` where present), transient database failures.
- `timeout` is set per task class (e.g. 15 minutes for a scene download) so a
  hung provider call cannot pin a worker slot.
- `expires` is set on bulk jobs so a backlog cannot execute a stale request
  hours later with obsolete parameters.

### Idempotency requirements

Every task must be safe to run twice, because retries and consumer restarts
will duplicate work. Rules:

- Tasks are keyed by a deterministic natural key
  (e.g. dataset + product id + processing level), and the ingest path
  **upserts** on that key rather than inserting blindly.
- Checksums (SHA-256) make re-ingesting the same object a no-op
  (ADR-0008).
- Partial work is committed per logical unit, so a retry resumes rather than
  restarts everything.
- Side effects outside the database (sending a notification) are performed
  only after the state change is committed, and are themselves idempotent
  (e.g. keyed by advisory id + channel).

### Failure handling

- Exceptions are captured by Huey; `store_intermediate_errors=True` keeps the
  first failure visible in the result store while retries remain.
- `on_error` handlers write a structured log entry (structlog) with task
  name, parameters (no secrets), attempt count and the exception type.
- Exhausted retries mark the task failed; failed tasks are **not** silently
  dropped — they remain queryable in the results table for replay.
- Poison-message protection: a task that fails deterministically is not
  re-enqueued in a tight loop; the failure path records the cause and stops.
- Worker processes exit non-zero on unrecoverable startup failures (e.g. the
  database is unreachable), so the orchestrator can restart them.

### Job observability

- `results=True` — task results and failures are stored in PostgreSQL and
  queryable without log aggregation.
- Huey signals are wired to structured logs for enqueue/execute/complete/error/
  retry/timeout events.
- Every task logs: task name, task id, attempt, duration, and the count of
  records processed.
- A `huey_pending`/`huey_task` health summary is exposed through the API
  readiness endpoint (M2) so operators see queue depth and failure counts.

## Consequences

- **Pros:** one database for application data *and* queue state; no extra
  service, no paid dependency; psycopg 3 only; native crontab/periodic
  scheduling with retries, backoff, timeouts and results storage; small
  surface area.
- **Cons:** Huey is a single-developer project (lower bus factor than
  Celery/RQ); queue tables live in the application database (schema changes
  need coordination); consumer throughput is single-process by default
  (scaling means running more consumer processes, which is fine for our
  workload but is not a distributed compute fabric); no built-in priority
  routing beyond `priority`.
- We accept the single-maintainer risk because the alternative (Celery) brings
  a broker service and a much larger operational surface for no current gain.
- PostgreSQL queue tables require the same DB role as the app unless a
  dedicated role is introduced later.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| ARQ | Maintenance-only mode — explicitly excluded by the task owner. |
| Celery + Redis/RabbitMQ | Requires an extra broker service to operate and monitor; disproportionate at this stage. |
| RQ + Redis | Same extra-service objection; fewer scheduling primitives. |
| APScheduler in-process | Scheduling state lives in the API process; no durable queue, no retries across restarts; does not scale horizontally. |
| Custom PostgreSQL queue table | Re-implementing a solved problem; Huey already provides exactly this with psycopg 3. |
| `huey.contrib.sql_huey` | Requires peewee — a second ORM in the stack. |
| Redis/Valkey storage | Adds a service; PostgreSQL reuse was a requirement. |

## Not decided yet

- Whether dedicated Huey tables live in the same schema or a `huey` schema.
- Separate queue names per worker vs. one shared queue with priority.
- Whether a dedicated DB role for the queue is required before production.

## Verification

- `huey[postgres]` installs and resolves psycopg 3 (already a project
  dependency) — verified in this repository's environment.
- The storage class and scheduling API used here were inspected from the
  installed distribution, not from memory.
- M2 must add: a smoke test that enqueues and executes a trivial task against
  the local PostgreSQL, and an integration test asserting retry/backoff
  behaviour and idempotent re-execution.
