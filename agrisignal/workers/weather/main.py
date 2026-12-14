"""Weather worker entry point.

Responsibilities (implemented in a later milestone):
- Retrieve meteorological time series (e.g. ERA5-Land reanalysis, GPM IMERG
  precipitation) through provider adapters.
- Normalise variables and units into the shared observation schema, preserving
  observation timestamps and provider quality flags.
- Store per-location coverage metadata so downstream models know when data is
  sparse or late — global weather coverage is not uniform.

Contract: long-running process launched as `python -m workers.weather.main`.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the weather ingestion loop. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "weather worker is planned for a later milestone; "
        "see docs/DATA_SOURCES.md for the planned products and licences"
    )


if __name__ == "__main__":
    main()
