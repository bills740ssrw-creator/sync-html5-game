"""Opt-in live-network test for the NASA POWER provider adapter."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import httpx
import pytest

from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import ProviderRequestError
from ingestion.providers.power import PowerProvider
from ingestion.providers.rate_limit import RateLimiter

RUN_LIVE_TESTS = os.environ.get("AGRISIGNAL_RUN_LIVE_TESTS") == "1"

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not RUN_LIVE_TESTS,
        reason="set AGRISIGNAL_RUN_LIVE_TESTS=1 to run live provider tests",
    ),
]


def _no_sleep(_seconds: float) -> None:
    """Prevent retry backoff from delaying a skipped or failed live request."""
    return None


@pytest.mark.live
def test_live_nasa_power_daily_point_for_india(tmp_path: Path) -> None:
    """Fetch one real three-day NASA POWER point series for the milestone geography."""
    client = httpx.Client(timeout=httpx.Timeout(30.0))
    provider = PowerProvider(
        client=client,
        cache=ResponseCache(tmp_path / "live-cache", ttl_seconds=3600),
        rate_limiter=RateLimiter(1000.0),
        base_url="https://power.larc.nasa.gov",
        max_retries=1,
        backoff_base_seconds=0.0,
        sleep=_no_sleep,
    )

    try:
        result = provider.fetch_daily_point(
            latitude=20.0,
            longitude=78.0,
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 3),
            parameters=("T2M",),
        )
    except (httpx.HTTPError, TimeoutError, OSError, ProviderRequestError) as exc:
        pytest.skip(f"NASA POWER live request unavailable: {exc}")
    finally:
        client.close()

    assert result.provenance.provider == "NASA_POWER"
    assert result.observations
    for observation in result.observations:
        assert observation.value is not None or observation.missing_data_reason is not None
        assert observation.unit
