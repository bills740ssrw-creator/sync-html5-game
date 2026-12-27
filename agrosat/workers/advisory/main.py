"""Advisory worker entry point.

Responsibilities (implemented in a later milestone):
- Compose farmer-facing advisories from crop model outputs and risk warnings,
  using deterministic, reviewable templates in the user's language.
- If and only if generative AI is used for *wording* later, it goes behind the
  provider abstraction, never sees unverifiable inputs, and cannot invent
  measurements: all numbers in advisories come from stored, provenance-backed
  data (AGENTS.md).
- Manage translation and localisation workflows.

Contract: long-running process launched as `python -m workers.advisory.main`.
"""

import structlog

logger = structlog.get_logger(__name__)


def main() -> None:
    """Run the advisory generation loop. Not implemented in Milestone 1."""
    raise NotImplementedError(
        "advisory generation arrives in a later milestone; risk outputs and "
        "translation workflow come first"
    )


if __name__ == "__main__":
    main()
