"""Satellite worker entry point.

Responsibilities (implemented in a later milestone):
- Retrieve products such as Sentinel-2 L2A, Landsat 8/9 and MODIS/VIIRS via
  provider adapters (NASA Earthdata, Copernicus Data Space).
- Prepare scenes for vegetation index computation (clipping to AOI, cloud
  masks per provider QC layers).
- Record pixel/scene quality and observation timestamps from provider
  metadata — never infer them.

Contract: long-running process launched as `python -m workers.satellite.main`.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the satellite ingestion loop. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "satellite worker is planned for a later milestone; "
        "see docs/DATA_SOURCES.md for the planned products and licences"
    )


if __name__ == "__main__":
    main()
