"""Deterministic contract tests for the NASA FIRMS provider adapter.

Every test here uses a mocked HTTP transport: no test needs the internet and
no test needs a MAP_KEY. The live service is exercised by
`test_firms_live.py`, which is skipped unless a MAP_KEY is configured.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
import pytest

from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderRateLimitedError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from ingestion.providers.firms import FirmsBoundingBox, FirmsProvider
from ingestion.providers.firms_products import (
    FIRMS_PRODUCTS,
    get_product,
    normalise_confidence,
)
from ingestion.providers.rate_limit import RateLimiter

MAP_KEY = "test-map-key-do-not-use"

#: A MODIS CSV payload shaped like the documented FIRMS area response.
MODIS_CSV = (
    "latitude,longitude,satellite,acquisition_time,confidence,brightness,FRP,"
    "brightness_uncertainty\n"
    "20.0500,78.0500,AQUA_MA_MODIS,2026-11-01 13:45:00,nominal,320.4,12.5,5.0\n"
    "20.0600,78.0600,TERRA_MA_MODIS,2026-11-01 13:50:00,high,315.2,30.1,4.5\n"
    "20.0700,78.0700,AQUA_MA_MODIS,2026-11-01 14:00:00,low,,,6.0\n"
)

#: A VIIRS near-real-time payload: single-letter confidence plus day/night.
VIIRS_NRT_CSV = (
    "latitude,longitude,satellite,acquisition_time,confidence,brightness,FRP,"
    "brightness_uncertainty,version,daynight\n"
    "20.0500,78.0500,SuomiNPP,2026-11-01 13:45:00,h,318.9,25.4,4.2,2.0,DAY\n"
)


def _no_sleep(_seconds: float) -> None:
    """Prevent retry backoff from slowing deterministic tests."""
    return None


def _make_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    tmp_path: Path,
    *,
    map_key: str | None = MAP_KEY,
    max_retries: int = 3,
) -> FirmsProvider:
    """Build a FIRMS provider whose HTTP client is backed by a mock transport."""
    return FirmsProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        cache=ResponseCache(tmp_path / "cache", ttl_seconds=3600),
        rate_limiter=RateLimiter(1000.0),
        map_key=map_key,
        base_url="https://firms.modaps.eosdis.nasa.gov",
        max_retries=max_retries,
        backoff_base_seconds=0.0,
        sleep=_no_sleep,
    )


def _csv_handler(
    body: str,
    calls: list[httpx.Request],
    *,
    status_code: int = 200,
) -> Callable[[httpx.Request], httpx.Response]:
    """Return a handler that records requests and serves one CSV payload."""

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status_code, text=body)

    return handler


def _bbox() -> FirmsBoundingBox:
    """A small box around the test coordinates."""
    return FirmsBoundingBox(west=77.5, south=19.5, east=78.5, north=20.5)


# --- request construction ---------------------------------------------------


def test_request_uses_the_documented_area_path(tmp_path: Path) -> None:
    """The adapter calls /api/area/csv/{key}/{source}/{bbox}/{range}/{date}."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    provider.fetch_detections(
        bbox=_bbox(),
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 1),
        product="MODIS_SP",
        day_range=1,
    )

    assert len(calls) == 1
    url = calls[0].url
    assert url.path == (f"/api/area/csv/{MAP_KEY}/MODIS_SP/77.5,19.5,78.5,20.5/1/2026-11-01")


def test_request_without_a_date_asks_for_the_most_recent_data(tmp_path: Path) -> None:
    """Without a start date the FIRMS service returns its most recent data."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert calls[0].url.path.endswith("/1")


def test_missing_map_key_is_a_configuration_error(tmp_path: Path) -> None:
    """Without a MAP_KEY the adapter refuses to call the service."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path, map_key=None)

    with pytest.raises(ProviderConfigurationError, match="AGRISIGNAL_FIRMS_MAP_KEY"):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


def test_unknown_product_is_rejected(tmp_path: Path) -> None:
    """Only documented FIRMS products may be requested."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path)

    with pytest.raises(ProviderConfigurationError, match="unknown FIRMS product"):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_999", day_range=1)


def test_day_range_above_five_is_rejected(tmp_path: Path) -> None:
    """FIRMS serves at most five days per request."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path)

    with pytest.raises(ProviderConfigurationError, match="DAY_RANGE"):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=6)


def test_window_longer_than_five_days_is_rejected(tmp_path: Path) -> None:
    """A window longer than the service limit is rejected before the call."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path)

    with pytest.raises(ProviderConfigurationError, match="at most 5 days"):
        provider.fetch_detections(
            bbox=_bbox(),
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 10),
            product="MODIS_SP",
            day_range=5,
        )


def test_point_endpoint_does_not_exist(tmp_path: Path) -> None:
    """FIRMS has no point endpoint, so the base contract method refuses."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path)

    with pytest.raises(ProviderConfigurationError, match="no point endpoint"):
        provider.fetch_observations(latitude=20.0, longitude=78.0, parameters=("T2M",))


# --- parsing ----------------------------------------------------------------


def test_csv_is_parsed_into_detections(tmp_path: Path) -> None:
    """Every documented column is interpreted and kept."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert len(result.detections) == 3
    first = result.detections[0]
    assert first.latitude == pytest.approx(20.05)
    assert first.longitude == pytest.approx(78.05)
    assert first.satellite == "AQUA_MA_MODIS"
    assert first.acquired_at.isoformat() == "2026-11-01T13:45:00+00:00"
    assert first.confidence == "nominal"
    assert first.confidence_raw == "nominal"
    assert first.brightness == pytest.approx(320.4)
    assert first.frp == pytest.approx(12.5)
    assert first.brightness_uncertainty == pytest.approx(5.0)


def test_standard_firms_columns_are_parsed(tmp_path: Path) -> None:
    """The usual acq_date/HHMM and bright_ti4 attributes are understood."""
    payload = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
        "instrument,confidence,version,bright_ti5,frp,daynight\n"
        "20.05,78.05,318.9,1.2,1.1,2026-11-01,1345,NPP,VIIRS,h,2.0NRT,290.1,25.4,D\n"
    )
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(payload, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="VIIRS_SNPP_NRT", day_range=1)

    detection = result.detections[0]
    assert detection.acquired_at.isoformat() == "2026-11-01T13:45:00+00:00"
    assert detection.brightness == pytest.approx(318.9)
    assert detection.frp == pytest.approx(25.4)
    assert detection.confidence == "high"
    assert detection.confidence_raw == "h"
    assert detection.extra == {
        "scan": "1.2",
        "track": "1.1",
        "instrument": "VIIRS",
        "bright_ti5": "290.1",
    }


@pytest.mark.parametrize(
    ("raw_time", "expected"),
    [
        ("9", "2024-05-01T00:09:00+00:00"),
        ("34", "2024-05-01T00:34:00+00:00"),
        ("148", "2024-05-01T01:48:00+00:00"),
        ("519", "2024-05-01T05:19:00+00:00"),
        ("1345", "2024-05-01T13:45:00+00:00"),
    ],
)
def test_acq_time_is_zero_padded_before_hhmm_parsing(
    tmp_path: Path, raw_time: str, expected: str
) -> None:
    """Live MODIS_SP omits leading zeroes in its UTC HHMM acquisition time."""
    payload = (
        "latitude,longitude,brightness,acq_date,acq_time,satellite,confidence\n"
        f"52.5388,39.641,308.8,2024-05-01,{raw_time},Aqua,76\n"
    )
    provider = _make_provider(_csv_handler(payload, []), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert result.detections[0].acquired_at.isoformat() == expected


def test_modis_nrt_percentage_confidence_is_not_recategorised(tmp_path: Path) -> None:
    """A numeric MODIS confidence stays raw instead of becoming VIIRS semantics."""
    payload = (
        "latitude,longitude,bright_ti4,acq_date,acq_time,satellite,confidence,frp\n"
        "20.05,78.05,320.4,2026-11-01,1345,Aqua,85,12.5\n"
    )
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(payload, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_NRT", day_range=1)

    detection = result.detections[0]
    assert detection.confidence is None
    assert detection.confidence_raw == "85"


def test_missing_measurements_stay_missing_and_never_become_zero(tmp_path: Path) -> None:
    """An empty FRP or brightness is missing data, not a zero measurement."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    third = result.detections[2]
    assert third.frp is None
    assert third.brightness is None
    assert third.confidence == "low"


def test_nrt_letter_confidence_is_normalised_and_preserved(tmp_path: Path) -> None:
    """VIIRS NRT reports h/n/l; the raw value stays available."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(VIIRS_NRT_CSV, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="VIIRS_SNPP_NRT", day_range=1)

    detection = result.detections[0]
    assert detection.confidence == "high"
    assert detection.confidence_raw == "h"
    assert detection.day_night == "DAY"
    assert detection.version == "2.0"


def test_viirs_sp_letter_confidence_is_normalised(tmp_path: Path) -> None:
    """Live VIIRS standard processing uses the same h/n/l encoding as NRT."""
    payload = (
        "latitude,longitude,bright_ti4,acq_date,acq_time,satellite,instrument,"
        "confidence,version,frp,daynight\n"
        "-31.31934,29.80741,298.74,2024-05-01,0,N,VIIRS,n,2,0.46,N\n"
    )
    provider = _make_provider(_csv_handler(payload, []), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="VIIRS_SNPP_SP", day_range=1)

    detection = result.detections[0]
    assert detection.confidence == "nominal"
    assert detection.confidence_raw == "n"
    assert detection.acquired_at.isoformat() == "2024-05-01T00:00:00+00:00"


@pytest.mark.parametrize(
    ("raw_confidence", "expected"),
    [("L", "low"), ("M", "nominal"), ("H", "high")],
)
def test_landsat_confidence_letters_are_normalised(
    tmp_path: Path, raw_confidence: str, expected: str
) -> None:
    """Live Landsat uses H/M/L; absent measurements remain null."""
    payload = (
        "latitude,longitude,path,row,scan,track,acq_date,acq_time,satellite,"
        "confidence,daynight\n"
        f"46.638048,-68.113047,011,027,3090,6933,2024-05-01,1518,L9,{raw_confidence},D\n"
    )
    provider = _make_provider(_csv_handler(payload, []), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="LANDSAT_NRT", day_range=1)

    detection = result.detections[0]
    assert detection.confidence == expected
    assert detection.confidence_raw == raw_confidence
    assert detection.brightness is None
    assert detection.frp is None


def test_unknown_columns_are_preserved(tmp_path: Path) -> None:
    """A new provider column is kept instead of being dropped."""
    payload = (
        "latitude,longitude,satellite,acquisition_time,confidence,brightness,FRP,"
        "brightness_uncertainty,new_column\n"
        "20.0,78.0,AQUA_MA_MODIS,2026-11-01 13:45:00,nominal,320.4,12.5,5.0,xyz\n"
    )
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(payload, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert result.detections[0].extra == {"new_column": "xyz"}


def test_empty_result_is_not_an_error(tmp_path: Path) -> None:
    """FIRMS answers an empty query with a sentence, not with an error."""
    calls: list[httpx.Request] = []
    provider = _make_provider(
        _csv_handler("No data found for the selected location/date.", calls), tmp_path
    )

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert result.detections == []


def test_response_without_a_header_is_rejected(tmp_path: Path) -> None:
    """A payload without the expected header cannot be understood."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler("something went wrong", calls), tmp_path)

    with pytest.raises(ProviderResponseError):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


def test_out_of_range_coordinates_are_rejected(tmp_path: Path) -> None:
    """A latitude outside [-90, 90] is a broken response, not a detection."""
    payload = (
        "latitude,longitude,satellite,acquisition_time,confidence,brightness,FRP,"
        "brightness_uncertainty\n"
        "120.0,78.0,AQUA_MA_MODIS,2026-11-01 13:45:00,nominal,320.4,12.5,5.0\n"
    )
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(payload, calls), tmp_path)

    with pytest.raises(ProviderResponseError, match="out-of-range latitude"):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


def test_unparsable_timestamp_is_rejected(tmp_path: Path) -> None:
    """A detection without a usable acquisition time is not stored."""
    payload = (
        "latitude,longitude,satellite,acquisition_time,confidence,brightness,FRP,"
        "brightness_uncertainty\n"
        "20.0,78.0,AQUA_MA_MODIS,not-a-date,nominal,320.4,12.5,5.0\n"
    )
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(payload, calls), tmp_path)

    with pytest.raises(ProviderResponseError, match="acquisition timestamp"):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


# --- errors -----------------------------------------------------------------


def test_invalid_map_key_is_an_authentication_error(tmp_path: Path) -> None:
    """FIRMS answers HTTP 400 'Invalid MAP_KEY.' for a wrong key."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler("Invalid MAP_KEY.", calls, status_code=400), tmp_path)

    with pytest.raises(ProviderAuthenticationError):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


def test_rate_limit_is_retried_and_then_reported(tmp_path: Path) -> None:
    """HTTP 429 is transient: the adapter retries and then reports it."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(429, text="Too many requests")

    provider = _make_provider(handler, tmp_path, max_retries=3)

    with pytest.raises(ProviderRateLimitedError):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert len(calls) == 3


def test_rate_limit_recovers_when_the_service_answers(tmp_path: Path) -> None:
    """A rate limit that clears is not an error for the caller."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, text="Too many requests")
        return httpx.Response(200, text=MODIS_CSV)

    provider = _make_provider(handler, tmp_path, max_retries=3)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert len(calls) == 2
    assert len(result.detections) == 3


def test_server_error_is_retried_and_then_reported(tmp_path: Path) -> None:
    """HTTP 5xx is transient as well."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503, text="Service unavailable")

    provider = _make_provider(handler, tmp_path, max_retries=2)

    with pytest.raises(ProviderUnavailableError):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert len(calls) == 2


def test_timeout_is_reported_as_a_timeout(tmp_path: Path) -> None:
    """A hanging request raises the timeout error of the taxonomy."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _make_provider(handler, tmp_path, max_retries=1)

    with pytest.raises(ProviderTimeoutError):
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)


# --- provenance and secret handling -----------------------------------------


def test_provenance_never_contains_the_map_key(tmp_path: Path) -> None:
    """The MAP_KEY travels in the URL path, so it must be redacted."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    result = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    provenance = result.provenance.as_dict()
    assert MAP_KEY not in provenance["request_url"]
    assert MAP_KEY not in json.dumps(provenance)
    assert "***" in provenance["request_url"]
    assert provenance["provider"] == "NASA_FIRMS"
    assert provenance["dataset_code"] == "FIRMS_MODIS_SP"
    assert provenance["license_information"]
    assert provenance["attribution"]


def test_cache_files_never_contain_the_map_key(tmp_path: Path) -> None:
    """The response cache is keyed by the redacted URL."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    for path in (tmp_path / "cache").glob("*.json"):
        assert MAP_KEY not in path.read_text(encoding="utf-8")


def test_error_messages_never_contain_the_map_key(tmp_path: Path) -> None:
    """A failing request must not leak the credential into the error."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _make_provider(handler, tmp_path, max_retries=1)

    with pytest.raises(ProviderTimeoutError) as excinfo:
        provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert MAP_KEY not in str(excinfo.value)


def test_second_call_is_served_from_the_cache(tmp_path: Path) -> None:
    """A repeated request does not hit the service again."""
    calls: list[httpx.Request] = []
    provider = _make_provider(_csv_handler(MODIS_CSV, calls), tmp_path)

    first = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)
    second = provider.fetch_detections(bbox=_bbox(), product="MODIS_SP", day_range=1)

    assert len(calls) == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.attempts == 0
    assert len(second.detections) == 3


# --- product catalogue ------------------------------------------------------


def test_every_documented_product_is_exposed() -> None:
    """The catalogue matches the SOURCE values of the FIRMS area service."""
    assert set(FIRMS_PRODUCTS) == {
        "MODIS_SP",
        "MODIS_NRT",
        "VIIRS_SNPP_SP",
        "VIIRS_SNPP_NRT",
        "VIIRS_NOAA20_SP",
        "VIIRS_NOAA20_NRT",
        "VIIRS_NOAA21_SP",
        "VIIRS_NOAA21_NRT",
        "LANDSAT_NRT",
    }


def test_products_carry_their_own_resolution_and_revisit() -> None:
    """MODIS, VIIRS and Landsat are not interchangeable."""
    assert get_product("MODIS_SP").spatial_resolution == "1 km"
    assert get_product("VIIRS_SNPP_NRT").spatial_resolution == "375 m"
    assert get_product("LANDSAT_NRT").spatial_resolution == "30 m"
    assert get_product("MODIS_SP").revisit == "daily"
    assert "3-hourly" in get_product("VIIRS_SNPP_NRT").revisit
    assert get_product("LANDSAT_NRT").area_coverage.startswith("United States")


def test_live_product_confidence_encodings_are_catalogued() -> None:
    """Catalogue metadata matches the live area responses sampled on 2026-12-18."""
    assert get_product("MODIS_SP").confidence_encoding == "percentage"
    assert get_product("MODIS_SP").confidence_levels == ("0-100",)
    for code in (
        "VIIRS_SNPP_SP",
        "VIIRS_SNPP_NRT",
        "VIIRS_NOAA20_SP",
        "VIIRS_NOAA20_NRT",
        "VIIRS_NOAA21_SP",
        "VIIRS_NOAA21_NRT",
    ):
        assert get_product(code).confidence_encoding == "letter"
        assert get_product(code).confidence_levels == ("h", "n", "l")
    assert get_product("LANDSAT_NRT").confidence_encoding == "letter"
    assert get_product("LANDSAT_NRT").confidence_levels == ("h", "m", "l")


def test_confidence_normalisation_covers_all_encodings() -> None:
    """Words and letters normalise; numeric confidence stays uncategorised."""
    product = get_product("MODIS_SP")
    nrt_product = get_product("VIIRS_SNPP_NRT")
    modis_nrt = get_product("MODIS_NRT")
    assert normalise_confidence("nominal", product) == "nominal"
    assert normalise_confidence("NOMINAL", product) == "nominal"
    assert normalise_confidence("h", nrt_product) == "high"
    assert normalise_confidence("n", nrt_product) == "nominal"
    assert normalise_confidence("l", nrt_product) == "low"
    assert normalise_confidence("nominal h", nrt_product) == "nominal"
    landsat = get_product("LANDSAT_NRT")
    assert normalise_confidence("H", landsat) == "high"
    assert normalise_confidence("M", landsat) == "nominal"
    assert normalise_confidence("L", landsat) == "low"
    assert normalise_confidence("85", modis_nrt) is None
    assert normalise_confidence("", product) is None
    assert normalise_confidence(None, product) is None


def test_datasets_are_discoverable(tmp_path: Path) -> None:
    """Every product is offered as a dataset with its documentation link."""
    provider = _make_provider(_csv_handler(MODIS_CSV, []), tmp_path)

    datasets = provider.list_datasets()

    assert len(datasets) == len(FIRMS_PRODUCTS)
    assert {dataset.code for dataset in datasets} == {
        product.dataset_code for product in FIRMS_PRODUCTS.values()
    }
    assert all(dataset.documentation_url for dataset in datasets)


# --- geometry helpers -------------------------------------------------------


def test_bounding_box_validation() -> None:
    """The bounding box must stay inside the documented FIRMS limits."""
    FirmsBoundingBox(west=-180, south=-90, east=180, north=90).validate()

    with pytest.raises(ProviderConfigurationError):
        FirmsBoundingBox(west=10, south=0, east=5, north=10).validate()
    with pytest.raises(ProviderConfigurationError):
        FirmsBoundingBox(west=10, south=10, east=20, north=5).validate()
    with pytest.raises(ProviderConfigurationError):
        FirmsBoundingBox(west=-200, south=0, east=20, north=10).validate()


def test_bounding_box_around_a_point() -> None:
    """The helper builds a valid box around a centroid."""
    box = FirmsBoundingBox.around(20.05, 78.05, radius_km=25)

    box.validate()
    assert box.west < 78.05 < box.east
    assert box.south < 20.05 < box.north
    expected_longitude_delta = 25.0 / (111.32 * math.cos(math.radians(20.05)))
    assert box.east - 78.05 == pytest.approx(expected_longitude_delta)
    assert 78.05 - box.west == pytest.approx(expected_longitude_delta)
