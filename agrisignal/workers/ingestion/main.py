"""Ingestion worker entry point.

Responsibilities (implemented in a later milestone):
- Own the registry of external data providers behind a common abstraction so
  providers stay interchangeable (AGENTS.md).
- Schedule and orchestrate retrieval jobs for satellite and weather workers.
- Enforce provenance: nothing is persisted without
  `shared_types.ObservationMetadata` (source, timestamps, units, quality).
- Track per-region data coverage — global coverage is NOT uniform
  (docs/DATA_SOURCES.md).

Contract: long-running process launched as `python -m workers.ingestion.main`.
Data flows through the database; this module never imports other workers.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the ingestion scheduler. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "ingestion worker is planned for a later milestone; "
        "see docs/DATA_SOURCES.md and AGENTS.md first"
    )


if __name__ == "__main__":
    main()
