# Architecture Decision Records

AgriSignal decisions are numbered and immutable once accepted; a change of
mind is a *new* ADR that supersedes an old one.

| ADR | Title | Status |
| --- | --- | --- |
| [ADR-001](../ARCHITECTURE.md#4-architectural-decisions-adr-summary) … [ADR-007](../ARCHITECTURE.md#4-architectural-decisions-adr-summary) | Modular monolith, DB access, provider abstraction, PostGIS, coverage-aware design, provenance-by-type, API versioning | Accepted (summarised in `docs/ARCHITECTURE.md`) |
| [ADR-0008](0008-raster-storage.md) | Raster storage: COG + object storage abstraction | Accepted |
| [ADR-0009](0009-coordinate-conventions.md) | Coordinate conventions and axis order | Accepted |
| [ADR-0010](0010-task-queue-huey.md) | Task queue: Huey with PostgreSQL storage | Accepted |
| [ADR-0011](0011-observation-coverage-schema.md) | Observation and coverage schema (proposed) | Proposed — schema not yet implemented |

## Format

Each ADR records: **Context** (forces), **Decision**, **Consequences**
(trade-offs), **Alternatives considered** (and why they lost), and
**Verification** (how we prove it holds). Decisions that constrain scientific
code additionally state what is explicitly *not* decided yet.
