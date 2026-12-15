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
import time
from typing import Any

from app.core.logging import configure_logging, get_logger
from app.core.queue import ensure_queue_ready
from ingestion.tasks import huey

logger = get_logger(__name__)

#: How long ``--once`` waits for the queue to drain before it gives up.
ONCE_TIMEOUT_SECONDS = 300.0

#: How often ``--once`` checks whether the queue is still empty.
POLL_INTERVAL_SECONDS = 0.5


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

    # Huey runs its consumer through a separate object. The thread worker type
    # is used because process mode is not supported on Windows.
    consumer = huey.create_consumer(worker_type="thread")
    logger.info(
        "worker.starting",
        queue=huey.name,
        mode="once" if args.once else "continuous",
    )

    if args.once:
        _drain_once(consumer)
        logger.info("worker.stopped", queue=huey.name, pending=huey.pending_count())
        return 0

    # Blocks until the worker is interrupted (Ctrl+C).
    consumer.run()
    logger.info("worker.stopped", queue=huey.name)
    return 0


def _drain_once(consumer: Any) -> None:
    """Run the queued jobs, then stop the consumer.

    The consumer is started, the queue is polled until it is empty (or the
    timeout elapses) and the consumer is then stopped gracefully, so a task
    that is still running is allowed to finish.
    """
    consumer.start()
    try:
        deadline = time.monotonic() + ONCE_TIMEOUT_SECONDS
        while huey.pending_count() > 0 and time.monotonic() < deadline:
            time.sleep(POLL_INTERVAL_SECONDS)
    finally:
        consumer.stop(graceful=True)


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main())
