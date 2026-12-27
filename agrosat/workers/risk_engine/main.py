"""Risk engine worker entry point.

Responsibilities (implemented in a later milestone):
- Evaluate transparent, threshold-based rules (heatwave, frost, drought,
  heavy rainfall, fire-weather) over modelled and observed time series.
- Emit warnings with explicit validity windows, affected geometry and the
  evidence (input observations) that triggered them.
- Every rule documents its threshold sources; no black-box scoring and no LLM
  involvement — see docs/AGRICULTURAL_MODELS.md (risk detection).

Contract: long-running process launched as `python -m workers.risk_engine.main`.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the risk evaluation loop. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "risk detection arrives in a later milestone; thresholds must be "
        "sourced and documented first (docs/AGRICULTURAL_MODELS.md)"
    )


if __name__ == "__main__":
    main()
