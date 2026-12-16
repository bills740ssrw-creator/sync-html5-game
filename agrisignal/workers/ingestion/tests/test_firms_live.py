"""Opt-in live-network test for the NASA FIRMS provider adapter.

The test needs a **free NASA MAP_KEY**:

    $env:AGRISIGNAL_FIRMS_MAP_KEY = "<your key>"
    $env:AGRISIGNAL_RUN_LIVE_TESTS = "1"
    .\\.venv\\Scripts\\python.exe -m pytest workers\\ingestion\\tests\\test_firms_live.py -q

Without both environment variables the test is skipped, never failed. The key
is read from the environment and is never written to a file, a log line or a
provenance record.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import ProviderError
from ingestion.providers.firms import FirmsBoundingBox, FirmsProvider
from ingestion.providers.rate_limit import RateLimiter

RUN_LIVE_TESTS = os.environ.get("AGRISIGNAL_RUN_LIVE_TESTS") == "1"
MAP_KEY = os.environ.get("AGRISIGNAL_FIRMS_MAP_KEY")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not RUN_LIVE_TESTS or not MAP_KEY,
        reason=(
            "set AGRISIGNAL_RUN_LIVE_TESTS=1 and AGRISIGNAL_FIRMS_MAP_KEY to run "
            "the live FIRMS test"
        ),
    ),
]


def _no_sleep(_seconds: float) -> None:
    """Prevent retry backoff from delaying a skipped or failed live request."""
    return None


@pytest.mark.live
def test_live_firms_area_query(tmp_path: Path) -> None:
    """Fetch real FIRMS detections for a small box in the milestone geography."""
    client = httpx.Client(timeout=httpx.Timeout(60.0))
    provider = FirmsProvider(
        client=client,
        cache=ResponseCache(tmp_path / "live-cache", ttl_seconds=3600),
        rate_limiter=RateLimiter(1000.0),
        map_key=MAP_KEY,
        base_url="https://firms.modaps.eosdis.nasa.gov",
        max_retries=1,
        backoff_base_seconds=0.0,
        sleep=_no_sleep,
    )

    # A recent day, because FIRMS only serves the past.
    day = date.today() - timedelta(days=3)
    bbox = FirmsBoundingBox(west=77.5, south=19.5, east=78.5, north=20.5)

    try:
        result = provider.fetch_detections(
            bbox=bbox,
            start_date=day,
            end_date=day,
            product="MODIS_SP",
            day_range=1,
        )
    except (httpx.HTTPError, TimeoutError, OSError, ProviderError) as exc:
        pytest.skip(f"NASA FIRMS live request unavailable: {exc}")
    finally:
        client.close()

    assert result.provenance.provider == "NASA_FIRMS"
    assert MAP_KEY not in result.provenance.as_dict()["request_url"]
    for detection in result.detections:
        assert -90.0 <= detection.latitude <= 90.0
        assert -180.0 <= detection.longitude <= 180.0
        assert detection.acquired_at is not None
        # A missing measurement stays missing; it never becomes zero.
        assert detection.frp is None or detection.frp >= 0.0
