"""Ingestion worker entry point.

The worker consumes the Huey queue and executes ingestion jobs. It runs in the
same Python environment as the API (modular monolith) and talks to the outside
world only through the provider adapters.

Windows (PowerShell), from the repository root:

    .\\.venv\\Scripts\\python.exe -m ingestion.main

Options:

    --once     process the queued jobs and exit
    --check    verify the queue connection and exit
"""

from __future__ import annotations

import argparse
import sys

from app.core.logging import configure_logging, get_logger
from app.core.queue import ensure_queue_ready
from ingestion.tasks import huey

logger = get_logger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="AgriSignal ingestion worker")
    parser.add_argument("--once", action="store_true", help="process the queued jobs and exit")
    parser.add_argument("--check", action="store_true", help="verify the queue connection and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Start the worker."""
    args = parse_args(argv)
    configure_logging()

    try:
        ensure_queue_ready(huey)
    except Exception as exc:
        logger.error("worker.queue_unavailable", error=str(exc))
        return 1

    if args.check:
        logger.info("worker.queue_ready", queue=huey.name)
        return 0

    logger.info("worker.starting", queue=huey.name, immediate=huey.immediate)
    if args.once:
        huey.start()
    else:
        huey.start()
    logger.info("worker.stopped", queue=huey.name)
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())
