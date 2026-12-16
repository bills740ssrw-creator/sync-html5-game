"""Live NASA FIRMS retrieval check.

Two modes:

1. **Provider check** (default) — performs one real FIRMS area request and
   prints the redacted request URL, the detection count and the first rows.
   No database is needed.
2. **Ingestion check** (``--field-id <uuid>``) — additionally runs the real
   ``ingest_firms_area`` task against the configured database, so detections
   and proximity alerts are persisted exactly as production would.

Usage (PowerShell, from the repository root):

    $env:AGRISIGNAL_FIRMS_MAP_KEY = "<your free MAP_KEY>"
    .\\.venv\\Scripts\\python.exe scripts\\firms_live_check.py
    .\\.venv\\Scripts\\python.exe scripts\\firms_live_check.py --field-id <uuid>

The MAP_KEY is read from the environment (or the repository ``.env``) and is
never printed, logged or written to disk.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import date, timedelta

sys.path.insert(0, "apps/api")
sys.path.insert(0, "workers")
sys.path.insert(0, "packages")

from app.core.config import get_settings  # noqa: E402
from ingestion.providers.cache import ResponseCache  # noqa: E402
from ingestion.providers.errors import ProviderError  # noqa: E402
from ingestion.providers.firms import FirmsBoundingBox, FirmsProvider  # noqa: E402
from ingestion.providers.rate_limit import RateLimiter  # noqa: E402


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="Live NASA FIRMS retrieval check")
    parser.add_argument(
        "--field-id",
        default=None,
        help="Run the real ingestion task for this field (requires a database).",
    )
    parser.add_argument("--product", default="MODIS_SP", help="FIRMS product code.")
    parser.add_argument("--days-ago", type=int, default=3, help="Days before today to query.")
    parser.add_argument("--radius-km", type=float, default=25.0, help="Search radius in km.")
    parser.add_argument("--latitude", type=float, default=20.05, help="Centre latitude.")
    parser.add_argument("--longitude", type=float, default=78.05, help="Centre longitude.")
    parser.add_argument("--limit", type=int, default=10, help="How many rows to print.")
    return parser.parse_args(argv)


def _provider(settings: object) -> FirmsProvider:
    """Build a FIRMS adapter from the application configuration."""
    import httpx

    return FirmsProvider(
        client=httpx.Client(timeout=settings.firms_timeout_seconds),  # type: ignore[attr-defined]
        cache=ResponseCache(  # type: ignore[attr-defined]
            settings.firms_cache_dir,  # type: ignore[attr-defined]
            ttl_seconds=settings.firms_cache_ttl_seconds,  # type: ignore[attr-defined]
        ),
        rate_limiter=RateLimiter(settings.firms_rate_limit_per_second),  # type: ignore[attr-defined]
        map_key=settings.firms_map_key,  # type: ignore[attr-defined]
        base_url=settings.firms_base_url,  # type: ignore[attr-defined]
        max_retries=settings.firms_max_retries,  # type: ignore[attr-defined]
        backoff_base_seconds=settings.firms_backoff_base_seconds,  # type: ignore[attr-defined]
    )


def _close(provider: FirmsProvider) -> None:
    """Close the HTTP client the script owns."""
    client = getattr(provider, "_client", None)
    if client is not None:
        client.close()


def _run_provider_check(args: argparse.Namespace, settings: object) -> int:
    """Perform one live area request and print what came back."""
    provider = _provider(settings)
    bbox = FirmsBoundingBox.around(args.latitude, args.longitude, radius_km=args.radius_km)
    day = date.today() - timedelta(days=args.days_ago)

    print(f"product       : {args.product}")
    print(f"window        : {day.isoformat()} (1 day)")
    print(f"bbox          : {bbox.as_path()}")
    try:
        result = provider.fetch_detections(
            bbox=bbox,
            start_date=day,
            end_date=day,
            product=args.product,
            day_range=1,
        )
    except ProviderError as exc:
        print(f"live request failed: {type(exc).__name__}: {exc}")
        return 1
    finally:
        _close(provider)

    print(f"request_url   : {result.request_url}")
    print(f"from_cache    : {result.from_cache}")
    print(f"detections    : {len(result.detections)}")
    for detection in result.detections[: args.limit]:
        print(
            f"  {detection.latitude:9.5f} {detection.longitude:10.5f} "
            f"{detection.satellite:<16} {detection.acquired_at.isoformat()} "
            f"confidence={detection.confidence} "
            f"frp={detection.frp} brightness={detection.brightness}"
        )
    if len(result.detections) > args.limit:
        print(f"  ... {len(result.detections) - args.limit} more")
    if not result.detections:
        print(
            "  no detection for this window — check the FIRMS data-availability "
            "service before reading an empty answer as 'no fire'"
        )
    return 0


def _run_ingestion_check(args: argparse.Namespace) -> int:
    """Run the real ingestion task for one field and report the outcome."""
    from app.core.db import get_session_factory
    from app.db.repositories.farms import FieldRepository
    from ingestion import tasks

    field_id = uuid.UUID(args.field_id)
    factory = get_session_factory()
    with factory() as session:
        field = FieldRepository(session).get(field_id)
        if field is None:
            print(f"field {field_id} not found")
            return 1
        owner_id = field.farm.owner_id

    day = date.today() - timedelta(days=args.days_ago)
    from app.services.fires import FirmsIngestionService

    with factory() as session:
        job = FirmsIngestionService(session).request_ingestion(
            user_id=owner_id,
            field_id=field_id,
            start_date=day,
            end_date=day,
            product=args.product,
            radius_km=args.radius_km,
        )
        job_id = job.id
    print(f"job_id        : {job_id}")

    outcome = tasks.run_firms_ingestion(job_id)
    print(f"outcome       : {outcome}")

    from sqlalchemy import select

    from app.db.models.fire import FireAlert
    from app.db.repositories.fires import FireDetectionRepository

    with factory() as session:
        nearby = FireDetectionRepository(session).list_near_field(
            field_id=field_id, radius_m=25_000.0, limit=10
        )
        alerts = [
            alert
            for alert in session.execute(select(FireAlert)).scalars()
            if alert.field_id == field_id
        ]
    print(f"nearby        : {len(nearby)} detection(s)")
    for item in nearby:
        print(
            f"  {item.detection.id} distance_m={item.distance_m:.1f} "
            f"inside_field={item.inside_field} confidence={item.detection.confidence}"
        )
    print(f"alerts        : {len(alerts)}")
    for alert in alerts:
        print(f"  {alert.id} status={alert.status} distance_m={alert.distance_m:.1f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the requested check."""
    args = _parse_args(argv)
    settings = get_settings()

    if not settings.firms_map_key:
        print(
            "AGRISIGNAL_FIRMS_MAP_KEY is not configured.\n"
            "Request a free key at "
            "https://firms.modaps.eosdis.nasa.gov/api/map_key/ (sent by email),\n"
            "then set it for this shell:\n"
            '    $env:AGRISIGNAL_FIRMS_MAP_KEY = "<your key>"\n'
            "or put it in the repository .env file."
        )
        return 2

    status = _run_provider_check(args, settings)
    if status != 0:
        return status

    if args.field_id:
        return _run_ingestion_check(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
