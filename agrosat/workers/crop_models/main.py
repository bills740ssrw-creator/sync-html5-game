"""Crop models worker entry point.

Responsibilities (implemented in a later milestone):
- Compute crop phenology from thermal time (growing degree days) using ONLY
  parameters from the source-cited crop catalogue.
- Implement the FAO-56 soil water balance (dual crop coefficient) exactly as
  published, with worked-example regression tests.
- Compute vegetation indices (NDVI, EVI, ...) from prepared satellite scenes.
- Never call an LLM. Scientific numbers come from published equations and
  cited parameters — see docs/AGRICULTURAL_MODELS.md.

Contract: long-running process launched as `python -m workers.crop_models.main`.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the crop model loop. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "crop models arrive in a later milestone; parameters must be sourced "
        "and cited first (docs/AGRICULTURAL_MODELS.md)"
    )


if __name__ == "__main__":
    main()
