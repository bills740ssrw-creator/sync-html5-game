"""Deterministic contract tests for the NASA POWER provider adapter."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from ingestion.providers.base import ProviderResult
from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import (
    ProviderRateLimitedError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from ingestion.providers.parameters import (
    CLIMATOLOGY,
    DAILY,
    DEFAULT_DAILY_PARAMETERS,
    HOURLY,
    POWER_PARAMETERS,
    get_parameter,
    validate_parameters,
)
from ingestion.providers.power import CLIMATOLOGY_MONTHS, PowerProvider
from ingestion.providers.rate_limit import RateLimiter

#: Verbatim point-response shape captured from the live NASA POWER API on 2026-12-15.
DAILY_PAYLOAD: dict[str, Any] = {
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [78.0, 20.0, 324.2]},
    "properties": {
        "parameter": {
            "T2M": {"20240101": 20.24, "20240102": 20.3, "20240103": 21.27},
            "PRECTOTCORR": {"20240101": 0.0, "20240102": -999.0, "20240103": 12.5},
        },
        "header": {
            "title": "NASA/POWER Source Native Resolution Daily Data",
            "api": {"version": "v2.10.5", "name": "POWER Daily API"},
            "sources": ["MERRA2"],
            "fill_value": -999.0,
            "time_standard": "LST",
            "start": "20240101",
            "end": "20240103",
        },
        "messages": [],
        "parameters": {
            "T2M": {"units": "C", "longname": "Temperature at 2 Meters"},
            "PRECTOTCORR": {"units": "mm/day", "longname": "Precipitation Corrected"},
        },
        "times": {"data": 0.104, "process": 0.01},
    },
}


def _no_sleep(_seconds: float) -> None:
    """Prevent retry backoff from slowing deterministic tests."""
    return None


def _make_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    tmp_path: Path,
    *,
    rate_limiter: RateLimiter | None = None,
    max_retries: int = 3,
) -> PowerProvider:
    """Build a POWER provider whose HTTP client is backed by a mock transport."""
    return PowerProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        cache=ResponseCache(tmp_path / "cache", ttl_seconds=3600),
        rate_limiter=rate_limiter or RateLimiter(1000.0),
        base_url="https://power.larc.nasa.gov",
        max_retries=max_retries,
        backoff_base_seconds=0.0,
        sleep=_no_sleep,
    )


def _json_handler(
    payload: Mapping[str, Any],
    calls: list[httpx.Request],
) -> Callable[[httpx.Request], httpx.Response]:
    """Return a handler that records requests and serves one JSON payload."""

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=deepcopy(dict(payload)))

    return handler


def _fetch_daily(provider: PowerProvider) -> ProviderResult:
    """Fetch the sample daily point series."""
    return provider.fetch_daily_point(
        latitude=20.0,
        longitude=78.0,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 3),
        parameters=("T2M", "PRECTOTCORR"),
    )


def test_daily_point_parses_one_observation_per_parameter_and_time_key(
    tmp_path: Path,
) -> None:
    """Every parameter/day pair becomes one UTC observation with the right type."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    result = _fetch_daily(provider)

    assert len(result.observations) == 6
    observations = {(item.variable, item.observed_at): item for item in result.observations}
    expected_times = {
        datetime(2024, 1, 1, tzinfo=UTC),
        datetime(2024, 1, 2, tzinfo=UTC),
        datetime(2024, 1, 3, tzinfo=UTC),
    }
    assert set(observations) == {
        (variable, observed_at)
        for variable in ("T2M", "PRECTOTCORR")
        for observed_at in expected_times
    }

    for day, expected_value in ((1, 20.24), (2, 20.3), (3, 21.27)):
        observation = observations[("T2M", datetime(2024, 1, day, tzinfo=UTC))]
        assert observation.value == pytest.approx(expected_value)
        assert observation.observed_at.tzinfo is UTC
        assert observation.observation_type == "daily_mean"

    for day in (1, 2, 3):
        observation = observations[("PRECTOTCORR", datetime(2024, 1, day, tzinfo=UTC))]
        assert observation.observation_type == "daily_total"


def test_provider_fill_value_is_an_explicit_missing_observation(tmp_path: Path) -> None:
    """NASA's -999 fill value is None with a reason, never a fabricated zero."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    result = _fetch_daily(provider)

    observations = {(item.variable, item.observed_at): item for item in result.observations}
    missing = observations[("PRECTOTCORR", datetime(2024, 1, 2, tzinfo=UTC))]
    assert missing.value is None
    assert missing.value != 0.0
    assert missing.missing_data_reason == "provider_fill_value"
    assert missing.variable == "PRECTOTCORR"


def test_native_units_are_normalised_and_preserved_in_quality_flags(tmp_path: Path) -> None:
    """Canonical units are used while the provider's native unit remains auditable."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    result = _fetch_daily(provider)

    temperature = next(item for item in result.observations if item.variable == "T2M")
    precipitation = next(item for item in result.observations if item.variable == "PRECTOTCORR")
    assert temperature.unit == "degC"
    assert temperature.native_unit == "C"
    assert temperature.quality_flags["native_unit"] == "C"
    assert precipitation.unit == "mm/day"
    assert precipitation.native_unit == "mm/day"
    assert precipitation.quality_flags["native_unit"] == "mm/day"


def test_provenance_contains_complete_source_and_request_metadata(tmp_path: Path) -> None:
    """Provenance identifies the provider, dataset, request, retrieval time and units."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    result = _fetch_daily(provider)

    provenance = result.provenance.as_dict()
    assert provenance["provider"] == "NASA_POWER"
    assert provenance["dataset_code"] == "POWER_AG_DAILY_POINT"
    assert provenance["documentation_url"] == "https://power.larc.nasa.gov/docs/services/api/"
    assert provenance["license_information"] == "CC BY 4.0"
    assert "NASA" in provenance["attribution"]

    request_url = urlparse(str(provenance["request_url"]))
    query = parse_qs(request_url.query)
    assert request_url.path == "/api/temporal/daily/point"
    assert query["community"] == ["AG"]
    assert query["latitude"] == ["20.0"]
    assert query["longitude"] == ["78.0"]
    assert query["start"] == ["20240101"]
    assert query["end"] == ["20240103"]
    assert query["format"] == ["JSON"]

    retrieved_at = datetime.fromisoformat(str(provenance["retrieved_at"]))
    assert retrieved_at.tzinfo is not None
    assert provenance["native_units"] == {"T2M": "C", "PRECTOTCORR": "mm/day"}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b'{"type":"Feature"}', id="missing-parameter-series"),
        pytest.param(b"not-json", id="invalid-json"),
        pytest.param(b'"plain string"', id="json-string"),
    ],
)
def test_invalid_response_payload_raises_provider_response_error(
    tmp_path: Path,
    body: bytes,
) -> None:
    """Payloads outside the documented Feature shape fail as response errors."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=body)

    provider = _make_provider(handler, tmp_path)

    with pytest.raises(ProviderResponseError):
        _fetch_daily(provider)


def test_read_timeout_is_retried_and_raises_provider_timeout_error(tmp_path: Path) -> None:
    """Read timeouts use the transient-error path and exhaust the retry budget."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("simulated read timeout", request=request)

    provider = _make_provider(handler, tmp_path)

    with pytest.raises(ProviderTimeoutError, match="timeout requesting"):
        _fetch_daily(provider)
    assert len(calls) == 3


def test_connection_error_is_retried_then_succeeds(tmp_path: Path) -> None:
    """A transient connection failure is retried and a later valid response wins."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("simulated connection failure", request=request)
        return httpx.Response(200, json=deepcopy(DAILY_PAYLOAD))

    provider = _make_provider(handler, tmp_path)

    result = _fetch_daily(provider)

    assert len(calls) == 2
    assert len(result.observations) == 6
    assert result.provenance.extra["request_attempts"] == 2


def test_http_400_is_not_retried(tmp_path: Path) -> None:
    """Client errors are permanent and must not consume the retry budget."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(400, json={"messages": [{"message": "invalid request"}]})

    provider = _make_provider(handler, tmp_path)

    with pytest.raises(ProviderResponseError, match="HTTP 400"):
        _fetch_daily(provider)
    assert len(calls) == 1


def test_http_429_is_retried_then_raises_rate_limited_error(tmp_path: Path) -> None:
    """Rate limiting is transient and is retried before being surfaced."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(429, json={"messages": [{"message": "slow down"}]})

    provider = _make_provider(handler, tmp_path)

    with pytest.raises(ProviderRateLimitedError, match="rate limited"):
        _fetch_daily(provider)
    assert len(calls) == 3


def test_http_500_is_retried_then_raises_unavailable_error(tmp_path: Path) -> None:
    """Server errors are transient and are retried before being surfaced."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500, json={"messages": [{"message": "server error"}]})

    provider = _make_provider(handler, tmp_path)

    with pytest.raises(ProviderUnavailableError, match="HTTP 500"):
        _fetch_daily(provider)
    assert len(calls) == 3


def test_identical_request_is_served_from_response_cache(tmp_path: Path) -> None:
    """A repeated request makes no second HTTP call and is marked as cached."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    first = _fetch_daily(provider)
    second = _fetch_daily(provider)

    assert len(calls) == 1
    assert first.provenance.extra["from_cache"] is False
    assert second.provenance.extra["from_cache"] is True
    assert len(second.observations) == len(first.observations)


def test_rate_limiter_is_invoked_with_the_configured_minimum_interval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The provider consults the configured client-side rate limiter."""
    calls: list[httpx.Request] = []
    limiter = RateLimiter(1000.0)
    wait = Mock(wraps=limiter.wait)
    monkeypatch.setattr(limiter, "wait", wait)
    provider = _make_provider(
        _json_handler(DAILY_PAYLOAD, calls),
        tmp_path,
        rate_limiter=limiter,
    )

    _fetch_daily(provider)

    assert limiter.min_interval == pytest.approx(1.0 / 1000.0)
    wait.assert_called_once_with()


def test_validate_parameters_rejects_t2m_max_at_hourly_resolution() -> None:
    """T2M_MAX is not a valid hourly POWER parameter."""
    with pytest.raises(ValueError, match="not available at hourly resolution"):
        validate_parameters(("T2M_MAX",), HOURLY)


def test_validate_parameters_rejects_unknown_parameter_with_value_error(
    tmp_path: Path,
) -> None:
    """Unknown codes are invalid input at both the guard and provider boundaries."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    with pytest.raises(ValueError, match="unknown NASA POWER parameter"):
        validate_parameters(("NOT_A_POWER_PARAMETER",), DAILY)
    with pytest.raises(KeyError, match="unknown NASA POWER parameter"):
        get_parameter("NOT_A_POWER_PARAMETER")
    with pytest.raises(ValueError, match="unknown NASA POWER parameter"):
        provider.fetch_daily_point(
            latitude=20.0,
            longitude=78.0,
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 3),
            parameters=("NOT_A_POWER_PARAMETER",),
        )
    assert calls == []


def test_power_parameter_catalogue_resolution_facts() -> None:
    """The catalogue pins the known hourly and daily availability constraints."""
    assert not POWER_PARAMETERS["T2M_MAX"].supports(HOURLY)
    assert not POWER_PARAMETERS["T2M_MIN"].supports(HOURLY)
    assert POWER_PARAMETERS["ALBEDO"].supports(HOURLY)
    assert not POWER_PARAMETERS["ALBEDO"].supports(DAILY)
    assert len(DEFAULT_DAILY_PARAMETERS) == 7
    assert all(
        code in POWER_PARAMETERS and POWER_PARAMETERS[code].supports(DAILY)
        for code in DEFAULT_DAILY_PARAMETERS
    )


def test_monthly_point_parses_monthly_and_annual_periods(tmp_path: Path) -> None:
    """YYYYMM and YYYY13 keys become monthly and annual mean observations."""
    payload = deepcopy(DAILY_PAYLOAD)
    payload["properties"]["parameter"] = {"T2M": {"202401": 20.24, "202413": 20.24}}
    payload["properties"]["parameters"] = {
        "T2M": {"units": "C", "longname": "Temperature at 2 Meters"}
    }
    payload["properties"]["header"]["start"] = "202401"
    payload["properties"]["header"]["end"] = "202413"
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(payload, calls), tmp_path)

    result = provider.fetch_monthly_point(
        latitude=20.0,
        longitude=78.0,
        start_year=2024,
        end_year=2024,
        parameters=("T2M",),
    )

    observations = {item.observation_type: item for item in result.observations}
    monthly = observations["monthly_mean"]
    annual = observations["annual_mean"]
    assert monthly.observed_at == datetime(2024, 1, 1, tzinfo=UTC)
    assert monthly.period_end == datetime(2024, 2, 1, tzinfo=UTC)
    assert annual.observed_at == datetime(2024, 1, 1, tzinfo=UTC)
    assert annual.period_end == datetime(2025, 1, 1, tzinfo=UTC)


def test_climatology_point_parses_monthly_and_annual_normals(tmp_path: Path) -> None:
    """Month labels and ANN become monthly and annual climatology means."""
    payload = deepcopy(DAILY_PAYLOAD)
    payload["properties"]["parameter"] = {
        "T2M": {**{month: 20.24 for month in CLIMATOLOGY_MONTHS}, "ANN": 20.24}
    }
    payload["properties"]["parameters"] = {
        "T2M": {"units": "C", "longname": "Temperature at 2 Meters"}
    }
    payload["properties"]["header"]["start"] = "2001"
    payload["properties"]["header"]["end"] = "2025"
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(payload, calls), tmp_path)

    result = provider.fetch_climatology_point(
        latitude=20.0,
        longitude=78.0,
        start_year=2001,
        end_year=2025,
        parameters=("T2M",),
    )

    observations = {item.quality_flags["period_label"]: item for item in result.observations}
    assert len(observations) == 13
    assert observations["JAN"].observation_type == "monthly_climatology_mean"
    assert observations["DEC"].observation_type == "monthly_climatology_mean"
    assert observations["ANN"].observation_type == "annual_climatology_mean"
    assert observations["JAN"].observed_at == datetime(2001, 1, 1, tzinfo=UTC)
    assert observations["JAN"].period_end == datetime(2026, 1, 1, tzinfo=UTC)
    assert observations["ANN"].observed_at == datetime(2001, 1, 1, tzinfo=UTC)
    assert observations["ANN"].period_end == datetime(2026, 1, 1, tzinfo=UTC)


def test_daily_request_url_uses_point_endpoint_and_required_query_parameters(
    tmp_path: Path,
) -> None:
    """The daily request targets the point endpoint with POWER's required query."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(DAILY_PAYLOAD, calls), tmp_path)

    _fetch_daily(provider)

    assert len(calls) == 1
    request = calls[0]
    assert request.method == "GET"
    assert request.url.path == "/api/temporal/daily/point"
    assert request.url.params["community"] == "AG"
    assert request.url.params["latitude"] == "20.0"
    assert request.url.params["longitude"] == "78.0"
    assert request.url.params["start"] == "20240101"
    assert request.url.params["end"] == "20240103"
    assert request.url.params["format"] == "JSON"
    assert request.url.params["parameters"] == "T2M,PRECTOTCORR"


def test_climatology_resolution_is_available_for_supported_parameters() -> None:
    """Climatology remains a supported catalogue resolution."""
    assert POWER_PARAMETERS["T2M"].supports(CLIMATOLOGY)


#: The shape the live API actually returns: the data series is nested under
#: ``properties.parameter`` while the metadata members are siblings of
#: ``properties`` at the top level. Captured verbatim from the live NASA POWER
#: API on 2026-12-15 and pinned here so the hybrid layout cannot regress.
LIVE_HYBRID_PAYLOAD: dict[str, Any] = {
    "type": "Feature",
    "geometry": {"type": "Point", "coordinates": [78.0, 20.0, 324.2]},
    "properties": {"parameter": {"T2M": {"20240101": 20.24, "20240102": 20.3}}},
    "header": {
        "title": "NASA/POWER Source Native Resolution Daily Data",
        "api": {"version": "v2.10.5", "name": "POWER Daily API"},
        "sources": ["MERRA2"],
        "fill_value": -999.0,
        "time_standard": "LST",
        "start": "20240101",
        "end": "20240103",
    },
    "messages": [],
    "parameters": {"T2M": {"units": "C", "longname": "Temperature at 2 Meters"}},
    "times": {"data": 0.06, "process": 0.01},
}


def test_live_hybrid_payload_yields_units_and_header_metadata(tmp_path: Path) -> None:
    """The live layout (metadata at the top level) is parsed like the nested one."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_json_handler(LIVE_HYBRID_PAYLOAD, calls), tmp_path)

    result = provider.fetch_daily_point(
        latitude=20.0,
        longitude=78.0,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 3),
        parameters=("T2M",),
    )

    assert len(result.observations) == 2
    assert result.observations[0].value == 20.24
    assert result.observations[0].unit == "degC"
    assert result.observations[0].native_unit == "C"
    assert result.provenance.native_units == {"T2M": "C"}
    assert result.provenance.collection == "v2.10.5"
    assert result.coverage.sources == ("MERRA2",)
    assert result.observations[0].quality_flags["time_standard"] == "LST"
    assert result.observations[0].quality_flags["grid_elevation_m"] == 324.2
