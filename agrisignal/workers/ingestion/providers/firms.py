"""NASA FIRMS provider adapter (active fire detections).

Implements the official FIRMS *area* web service documented at
https://firms.modaps.eosdis.nasa.gov/api/area/ (checked 2026-12-16):

    GET /api/area/csv/{MAP_KEY}/{SOURCE}/{AREA_COORDINATES}/{DAY_RANGE}[/{DATE}]

* ``MAP_KEY`` — a free key issued by NASA; it travels **in the path**, so the
  adapter redacts it everywhere the request URL is stored, logged or returned.
* ``SOURCE`` — the product, e.g. ``MODIS_SP`` or ``VIIRS_SNPP_NRT``; see
  :mod:`ingestion.providers.firms_products`.
* ``AREA_COORDINATES`` — ``west,south,east,north`` (longitude first) or the
  literal ``world``; the maximum boundary is ``-180,-90,180,90``.
* ``DAY_RANGE`` — 1..5 days per request.
* ``DATE`` — optional ``YYYY-MM-DD`` start date; without it the service
  returns the most recent data.

The response is CSV. FIRMS commonly reports ``acq_date`` and ``acq_time``
separately, with ``bright_ti4`` as the brightness column; some payloads use a
combined ``acquisition_time`` and a ``brightness`` column. Both forms are
accepted. The parser is header driven: every column the provider sends is
preserved, known columns are interpreted and unknown columns are kept in the
quality flags, so a new provider column can never be silently dropped.

A FIRMS detection is a **point where a satellite pixel was classified as
fire**. It is not a fire perimeter, not a burned area and not a verified fire
boundary — the adapter never claims otherwise.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from ingestion.providers.base import (
    BaseProvider,
    Provenance,
    ProviderCoverage,
    ProviderDataset,
    ProviderResult,
)
from ingestion.providers.errors import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderError,
    ProviderResponseError,
)
from ingestion.providers.firms_products import (
    DEFAULT_PRODUCT,
    FIRMS_PRODUCTS,
    FirmsProduct,
    get_product,
    normalise_confidence,
)

#: Maximum number of days FIRMS serves in a single request.
MAX_DAY_RANGE = 5

#: Maximum number of transactions a MAP_KEY may spend per 10 minutes.
MAP_KEY_TRANSACTIONS_PER_10_MINUTES = 5000

#: Body FIRMS returns when a query legitimately contains no detection.
NO_DATA_MARKERS = (
    "no data found",
    "no data",
)

#: Documented CSV columns and how they are interpreted.
KNOWN_COLUMNS = {
    "latitude",
    "longitude",
    "satellite",
    "acquisition_time",
    "acq_date",
    "acq_time",
    "confidence",
    "brightness",
    "bright_ti4",
    "frp",
    "brightness_uncertainty",
    "version",
    "daynight",
}


@dataclass(frozen=True)
class FirmsBoundingBox:
    """A WGS84 bounding box (west, south, east, north) — longitude first."""

    west: float
    south: float
    east: float
    north: float

    def validate(self) -> None:
        """Raise when the box is outside the documented FIRMS limits."""
        if not (-180.0 <= self.west <= 180.0 and -180.0 <= self.east <= 180.0):
            raise ProviderConfigurationError(
                "FIRMS bounding box longitude must be within [-180, 180]"
            )
        if not (-90.0 <= self.south <= 90.0 and -90.0 <= self.north <= 90.0):
            raise ProviderConfigurationError("FIRMS bounding box latitude must be within [-90, 90]")
        if self.west >= self.east:
            raise ProviderConfigurationError("FIRMS bounding box west must be smaller than east")
        if self.south >= self.north:
            raise ProviderConfigurationError("FIRMS bounding box south must be smaller than north")

    def as_path(self) -> str:
        """Return the ``west,south,east,north`` path segment."""
        return f"{self.west},{self.south},{self.east},{self.north}"

    @classmethod
    def world(cls) -> FirmsBoundingBox:
        """The global bounding box documented by FIRMS."""
        return cls(west=-180.0, south=-90.0, east=180.0, north=90.0)

    @classmethod
    def around(
        cls, latitude: float, longitude: float, *, radius_km: float = 25.0
    ) -> FirmsBoundingBox:
        """Build a box around a point (approximate, WGS84 degrees)."""
        if radius_km <= 0:
            raise ProviderConfigurationError("radius_km must be positive")
        lat_delta = radius_km / 111.32
        # Longitude degrees shrink towards the poles. Using the latitude
        # itself here would make every mid-latitude search box far too narrow.
        cos_lat = max(abs(math.cos(math.radians(latitude))), 1e-6)
        lon_delta = radius_km / (111.32 * cos_lat)
        box = cls(
            west=max(-180.0, longitude - lon_delta),
            south=max(-90.0, latitude - lat_delta),
            east=min(180.0, longitude + lon_delta),
            north=min(90.0, latitude + lat_delta),
        )
        box.validate()
        return box


@dataclass(frozen=True)
class FirmsDetection:
    """One fire detection reported by FIRMS."""

    latitude: float
    longitude: float
    satellite: str
    acquired_at: datetime
    confidence: str | None
    confidence_raw: str | None
    brightness: float | None
    brightness_uncertainty: float | None
    frp: float | None
    version: str | None
    day_night: str | None
    extra: Mapping[str, str] = field(default_factory=dict)

    @property
    def source_id(self) -> str:
        """A stable, provider-derived identifier for this detection.

        FIRMS does not publish a detection identifier in the area service, so
        the deterministic key documented in FIRMS_INTEGRATION.md is used:
        satellite + acquisition time + coordinates rounded to five decimals
        (about one metre).
        """
        raw = (
            f"{self.satellite}|{self.acquired_at.astimezone(UTC).isoformat()}"
            f"|{self.latitude:.5f}|{self.longitude:.5f}"
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def idempotency_key(self, product_code: str) -> str:
        """Deterministic key that makes re-ingestion a no-op."""
        return f"FIRMS:{product_code}:{self.source_id}"


@dataclass(frozen=True)
class FirmsResult:
    """The outcome of one FIRMS area request."""

    detections: list[FirmsDetection]
    provenance: Provenance
    coverage: ProviderCoverage
    warnings: list[str] = field(default_factory=list)
    request_url: str = ""
    from_cache: bool = False
    attempts: int = 0


class FirmsProvider(BaseProvider):
    """Adapter for the NASA FIRMS active-fire web service."""

    provider_name = "NASA_FIRMS"

    BASE_URL = "https://firms.modaps.eosdis.nasa.gov"
    LANDING_PAGE = "https://firms.modaps.eosdis.nasa.gov/"
    DOCUMENTATION_URL = "https://firms.modaps.eosdis.nasa.gov/api/"
    LICENSE_INFORMATION = (
        "NASA Earth Science data are openly available under the NASA Earth "
        "Science Data and Information System data use policy "
        "(https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/"
        "data-use-policy)."
    )
    ATTRIBUTION = (
        "Fire Information for Resource Management System (FIRMS) by NASA "
        "[FIRMS Team]. https://firms.modaps.eosdis.nasa.gov/"
    )

    AREA_PATH = "/api/area/csv"

    def __init__(
        self,
        *,
        map_key: str | None = None,
        base_url: str = BASE_URL,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._map_key = map_key or None
        self._base_url = base_url.rstrip("/")

    # --- configuration -------------------------------------------------------

    @property
    def base_url(self) -> str:
        """Base URL of the FIRMS service."""
        return self._base_url

    @property
    def map_key_configured(self) -> bool:
        """Whether a MAP_KEY is available."""
        return bool(self._map_key)

    def _require_map_key(self) -> str:
        if not self._map_key:
            raise ProviderConfigurationError(
                "AGRISIGNAL_FIRMS_MAP_KEY is not configured; request a free MAP_KEY at "
                "https://firms.modaps.eosdis.nasa.gov/api/map_key/"
            )
        return self._map_key

    def _build_url(
        self,
        *,
        source: str,
        bbox: FirmsBoundingBox,
        day_range: int,
        start_date: date | None,
    ) -> str:
        """Build the request URL (this URL contains the MAP_KEY)."""
        key = self._require_map_key()
        path = f"{self.AREA_PATH}/{key}/{source}/{bbox.as_path()}/{day_range}"
        if start_date is not None:
            path = f"{path}/{start_date.isoformat()}"
        return f"{self._base_url}{path}"

    def _redact(self, url: str) -> str:
        """Replace the MAP_KEY in a URL with a placeholder."""
        if not self._map_key:
            return url
        return url.replace(self._map_key, "***")

    # --- discovery -----------------------------------------------------------

    def list_datasets(self) -> list[ProviderDataset]:
        """Return every FIRMS product this adapter can request."""
        datasets: list[ProviderDataset] = []
        for product in FIRMS_PRODUCTS.values():
            datasets.append(
                ProviderDataset(
                    provider=self.provider_name,
                    code=product.dataset_code,
                    name=product.name,
                    description=product.notes,
                    temporal_resolution=product.temporal_resolution,
                    spatial_resolution=product.spatial_resolution,
                    units=product.units,
                    parameters=("fire_detection",),
                    documentation_url=product.documentation_url,
                    license_information=self.LICENSE_INFORMATION,
                    attribution=self.ATTRIBUTION,
                )
            )
        return datasets

    def discover_coverage(
        self,
        *,
        resolution: str = "daily",
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> ProviderCoverage:
        """Describe the requested window.

        The FIRMS area service publishes no coverage metadata for a query: it
        either returns detections or says that none were found. The coverage
        is therefore the requested window, and the real evidence of coverage
        is the set of returned detections.
        """
        return ProviderCoverage(
            dataset_code=f"FIRMS_{DEFAULT_PRODUCT}",
            temporal_resolution=resolution,
            start_at=datetime.combine(start_date, datetime.min.time(), tzinfo=UTC)
            if start_date
            else None,
            end_at=datetime.combine(end_date, datetime.min.time(), tzinfo=UTC)
            if end_date
            else None,
            spatial_resolution=None,
            sources=tuple(FIRMS_PRODUCTS),
            status="available",
            notes=(
                "FIRMS publishes no per-query coverage metadata; coverage is "
                "evidenced by the detections returned for the requested window."
            ),
        )

    def fetch_observations(
        self,
        *,
        resolution: str = "daily",
        latitude: float,
        longitude: float,
        parameters: Sequence[str],
        start_date: date | None = None,
        end_date: date | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
    ) -> ProviderResult:
        """Not supported: FIRMS has no point endpoint.

        FIRMS serves fire detections for an area, never for a single point, so
        callers must use :meth:`fetch_detections` with a bounding box.
        """
        raise ProviderConfigurationError(
            "NASA FIRMS has no point endpoint; use fetch_detections() with a bounding box instead"
        )

    # --- retrieval -----------------------------------------------------------

    def fetch_detections(
        self,
        *,
        bbox: FirmsBoundingBox,
        start_date: date | None = None,
        end_date: date | None = None,
        product: str = DEFAULT_PRODUCT,
        day_range: int = 1,
    ) -> FirmsResult:
        """Retrieve fire detections for a bounding box.

        Args:
            bbox: the area to query (WGS84, longitude first).
            start_date: first day of the requested window; ``None`` asks for
                the most recent data.
            end_date: last day of the requested window (inclusive).
            product: FIRMS product code, see
                :mod:`ingestion.providers.firms_products`.
            day_range: number of days the service may return in one request
                (1..5, the documented maximum).

        Raises:
            ProviderConfigurationError: for an invalid request or a missing
                MAP_KEY.
            ProviderAuthenticationError: when FIRMS rejects the MAP_KEY.
            ProviderResponseError: when the payload cannot be understood.
        """
        product_code = product.upper()
        if product_code not in FIRMS_PRODUCTS:
            raise ProviderConfigurationError(
                f"unknown FIRMS product {product!r}; known products: "
                f"{', '.join(sorted(FIRMS_PRODUCTS))}"
            )
        if not 1 <= day_range <= MAX_DAY_RANGE:
            raise ProviderConfigurationError(
                f"FIRMS DAY_RANGE must be between 1 and {MAX_DAY_RANGE}"
            )
        if start_date is not None and end_date is not None and end_date < start_date:
            raise ProviderConfigurationError("end_date must not be before start_date")
        if start_date is not None and end_date is not None:
            span = (end_date - start_date).days + 1
            if span > MAX_DAY_RANGE:
                raise ProviderConfigurationError(
                    f"FIRMS serves at most {MAX_DAY_RANGE} days per request; "
                    f"the requested window covers {span} days"
                )
        bbox.validate()

        product_info = get_product(product_code)
        url = self._build_url(
            source=product_code,
            bbox=bbox,
            day_range=day_range,
            start_date=start_date,
        )
        redacted_url = self._redact(url)

        try:
            body, metadata = self._get_text(url, cache_url=redacted_url)
        except ProviderError as exc:
            raise self._sanitise(exc, redacted_url) from None

        detections, warnings = self._parse_csv(body, product_info, redacted_url)

        coverage = ProviderCoverage(
            dataset_code=product_info.dataset_code,
            temporal_resolution=product_info.temporal_resolution,
            start_at=datetime.combine(start_date, datetime.min.time(), tzinfo=UTC)
            if start_date
            else None,
            end_at=datetime.combine(end_date, datetime.min.time(), tzinfo=UTC)
            if end_date
            else None,
            spatial_resolution=product_info.spatial_resolution,
            sources=(product_info.satellite,),
            status="available",
            notes=product_info.notes,
        )

        provenance = Provenance(
            provider=self.provider_name,
            dataset_code=product_info.dataset_code,
            landing_page=self.LANDING_PAGE,
            documentation_url=product_info.documentation_url,
            license_information=self.LICENSE_INFORMATION,
            attribution=self.ATTRIBUTION,
            request_url=redacted_url,
            retrieved_at=metadata.retrieved_at,
            collection=product_info.collection,
            source_timestamp=None,
            native_units=product_info.units,
            extra={
                "product_code": product_code,
                "satellite": product_info.satellite,
                "instrument": product_info.instrument,
                "spatial_resolution": product_info.spatial_resolution,
                "spatial_resolution_m": product_info.spatial_resolution_m,
                "temporal_resolution": product_info.temporal_resolution,
                "revisit": product_info.revisit,
                "confidence_encoding": product_info.confidence_encoding,
                "area_coverage": product_info.area_coverage,
                "map_key_transactions_per_10_minutes": MAP_KEY_TRANSACTIONS_PER_10_MINUTES,
                "from_cache": metadata.from_cache,
                "request_attempts": metadata.attempts,
            },
        )

        return FirmsResult(
            detections=detections,
            provenance=provenance,
            coverage=coverage,
            warnings=warnings,
            request_url=redacted_url,
            from_cache=metadata.from_cache,
            attempts=metadata.attempts,
        )

    # --- parsing -------------------------------------------------------------

    def _parse_csv(
        self, body: str, product: FirmsProduct, url: str
    ) -> tuple[list[FirmsDetection], list[str]]:
        """Parse a FIRMS CSV payload into detections.

        The parser is header driven: known columns are interpreted, unknown
        columns are preserved in ``extra`` so no provider value is lost.
        """
        warnings: list[str] = []
        text = body.strip()
        if not text:
            return [], warnings
        lowered = text.lower()
        if any(marker in lowered for marker in NO_DATA_MARKERS):
            # FIRMS answers an empty query with a plain sentence.
            return [], warnings

        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise ProviderResponseError(f"FIRMS returned a payload without a CSV header: {url}")
        header = {name.strip().lower() for name in reader.fieldnames if name}
        missing = {"latitude", "longitude"} - header
        if not ({"acquisition_time"} <= header or {"acq_date", "acq_time"} <= header):
            missing.add("acquisition_time or acq_date+acq_time")
        if missing:
            raise ProviderResponseError(
                f"FIRMS response is missing required column(s) {sorted(missing)}: {url}"
            )

        detections: list[FirmsDetection] = []
        for line_number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            detections.append(self._parse_row(row, product, url, line_number))
        return detections, warnings

    def _parse_row(
        self,
        row: Mapping[str, str | None],
        product: FirmsProduct,
        url: str,
        line_number: int,
    ) -> FirmsDetection:
        """Turn one CSV row into a detection, preserving the provider values."""
        normalised = {
            (key or "").strip().lower(): (value or "").strip() for key, value in row.items()
        }

        latitude = self._parse_float(normalised.get("latitude"))
        longitude = self._parse_float(normalised.get("longitude"))
        if latitude is None or longitude is None:
            raise ProviderResponseError(f"FIRMS row {line_number} has no usable coordinates: {url}")
        if not -90.0 <= latitude <= 90.0:
            raise ProviderResponseError(
                f"FIRMS row {line_number} has an out-of-range latitude {latitude}: {url}"
            )
        if not -180.0 <= longitude <= 180.0:
            raise ProviderResponseError(
                f"FIRMS row {line_number} has an out-of-range longitude {longitude}: {url}"
            )

        acquired_at = self._parse_timestamp(normalised.get("acquisition_time"))
        if acquired_at is None:
            acquired_at = self._parse_date_time(
                normalised.get("acq_date"), normalised.get("acq_time")
            )
        if acquired_at is None:
            raise ProviderResponseError(
                f"FIRMS row {line_number} has no usable acquisition timestamp: {url}"
            )

        confidence_raw = normalised.get("confidence") or None
        confidence = normalise_confidence(confidence_raw, product)

        extra = {
            key: value
            for key, value in normalised.items()
            if key not in KNOWN_COLUMNS and value not in (None, "")
        }

        return FirmsDetection(
            latitude=latitude,
            longitude=longitude,
            satellite=normalised.get("satellite") or product.satellite,
            acquired_at=acquired_at,
            confidence=confidence,
            confidence_raw=confidence_raw,
            brightness=self._parse_float(
                normalised.get("brightness") or normalised.get("bright_ti4")
            ),
            brightness_uncertainty=self._parse_float(normalised.get("brightness_uncertainty")),
            frp=self._parse_float(normalised.get("frp")),
            version=normalised.get("version") or None,
            day_night=normalised.get("daynight") or None,
            extra=extra,
        )

    @staticmethod
    def _parse_float(value: str | None) -> float | None:
        """Parse a provider number; an empty value means *missing*, not zero."""
        if value is None:
            return None
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None

    @staticmethod
    def _parse_timestamp(value: str | None) -> datetime | None:
        """Parse a combined FIRMS acquisition timestamp (UTC, no offset)."""
        if value is None:
            return None
        text = value.strip()
        if not text:
            return None
        for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(text, pattern).replace(tzinfo=UTC)
            except ValueError:
                continue
        return None

    @staticmethod
    def _parse_date_time(date_value: str | None, time_value: str | None) -> datetime | None:
        """Parse FIRMS's usual ``acq_date`` and ``HHMM`` ``acq_time`` pair."""
        if not date_value or not time_value:
            return None
        try:
            day = date.fromisoformat(date_value.strip())
        except ValueError:
            return None
        text = time_value.strip()
        # FIRMS emits an integer-like HHMM value without leading zeroes:
        # "9" means 00:09 UTC and "148" means 01:48 UTC. Parsing those
        # directly with %H%M either rejects them or shifts the acquisition
        # time, so restore the documented four-character width first.
        if text.isdigit() and len(text) <= 4:
            text = text.zfill(4)
        patterns: tuple[str, ...] = ("%H%M", "%H:%M", "%H:%M:%S")
        if text.isdigit() and len(text) == 6:
            patterns = ("%H%M%S", *patterns)
        for pattern in patterns:
            try:
                parsed = datetime.strptime(text, pattern).time()
                return datetime.combine(day, parsed, tzinfo=UTC)
            except ValueError:
                continue
        return None

    # --- errors --------------------------------------------------------------

    def _sanitise(self, exc: ProviderError, redacted_url: str) -> ProviderError:
        """Rebuild an error without the MAP_KEY and with the right class.

        FIRMS answers a wrong or missing key with HTTP 400 and the body
        ``Invalid MAP_KEY.``. That is an authentication problem, not a
        response problem, and it must not be retried automatically.
        """
        message = str(exc)
        if "HTTP 400" in message and "MAP_KEY" in message:
            return ProviderAuthenticationError(
                "FIRMS rejected the MAP_KEY (HTTP 400 'Invalid MAP_KEY.'); check "
                "AGRISIGNAL_FIRMS_MAP_KEY"
            )
        if "HTTP 401" in message or "HTTP 403" in message:
            return ProviderAuthenticationError(
                "FIRMS rejected the MAP_KEY; check AGRISIGNAL_FIRMS_MAP_KEY"
            )
        # Replace the (possibly secret-bearing) URL with the redacted one.
        cleaned = message.replace(self._map_key or "\0", "***") if self._map_key else message
        if isinstance(exc, ProviderResponseError):
            return ProviderResponseError(cleaned)
        return type(exc)(cleaned)

    def max_age_for(self, product: str = DEFAULT_PRODUCT) -> timedelta:
        """How old a detection of this product may be and still be actionable.

        Near-real-time detections are removed by FIRMS once the standard
        processing arrives, so they are only trustworthy for a short window.
        """
        product_info = get_product(product)
        if product_info.near_real_time:
            return timedelta(hours=6)
        return timedelta(days=1)
