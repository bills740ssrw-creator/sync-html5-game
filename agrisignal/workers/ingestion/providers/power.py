"""NASA POWER provider adapter.

Implements the official public POWER temporal API (no API key required):

* daily point      — ``/api/temporal/daily/point``
* daily regional   — ``/api/temporal/daily/regional``
* monthly point    — ``/api/temporal/monthly/point`` (monthly + annual series)
* monthly regional — ``/api/temporal/monthly/regional``
* climatology point— ``/api/temporal/climatology/point``
* climatology regional — ``/api/temporal/climatology/regional``

Verified against the live API on 2026-12-15:

* Point responses are GeoJSON-shaped, but **hybrid**: the data series sits
  under ``properties.parameter`` while the metadata members are siblings of
  ``properties`` at the top level::

      {"type": "Feature",
       "geometry": {"type": "Point", "coordinates": [lon, lat, grid_elevation_m]},
       "properties": {"parameter": {"T2M": {"20240101": 20.24}}},
       "header": {"api": {...}, "sources": [...], "fill_value": -999.0,
                  "time_standard": "LST", "start": "...", "end": "..."},
       "messages": [],
       "parameters": {"T2M": {"units": "C", "longname": "Temperature at 2 Meters"}},
       "times": {"data": 0.06, "process": 0.01}}

  The unit metadata lives in ``parameters``; there is no ``parameters_metadata``
  member. The adapter accepts both placements (nested under ``properties`` or
  at the top level) because the service has shipped both shapes.

* Missing values are the numeric fill value ``-999.0``, repeated in
  ``header.fill_value``. They are recorded as explicit missing observations —
  never as zero.

* Time keys are ``YYYYMMDD`` (daily), ``YYYYMM`` plus ``YYYY13`` (monthly and
  annual) and ``JAN``..``DEC`` plus ``ANN`` (climatology).

POWER is a **reanalysis/modelled** product derived from MERRA-2, GEOS-IT and
satellite radiation products. Its grid cells are roughly 50 km across, so a
point request returns a grid-cell estimate — not a measurement at the
requested field, and not a forecast.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode

from ingestion.providers.base import (
    BaseProvider,
    FetchMetadata,
    ObservationValue,
    Provenance,
    ProviderCoverage,
    ProviderDataset,
    ProviderResult,
)
from ingestion.providers.errors import ProviderConfigurationError, ProviderResponseError
from ingestion.providers.parameters import (
    AG_COMMUNITY,
    CLIMATOLOGY,
    DAILY,
    MONTHLY,
    POWER_PARAMETERS,
    get_parameter,
    normalise_unit,
    validate_parameters,
)

#: Month labels used by the climatology endpoint, in calendar order.
CLIMATOLOGY_MONTHS = (
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
)

#: Default precomputed climatology period documented by NASA POWER.
DEFAULT_CLIMATOLOGY_START_YEAR = 2001
DEFAULT_CLIMATOLOGY_END_YEAR = 2025

#: Earliest date served by the daily API for meteorological parameters.
EARLIEST_DAILY_DATE = date(1981, 1, 1)
#: Earliest date served by the daily API for solar parameters.
EARLIEST_SOLAR_DATE = date(1984, 1, 1)

MONTH_INDEX = {name: index for index, name in enumerate(CLIMATOLOGY_MONTHS, start=1)}


@dataclass(frozen=True)
class BoundingBox:
    """A WGS84 bounding box (west, south, east, north)."""

    west: float
    south: float
    east: float
    north: float

    def as_params(self) -> dict[str, str]:
        """Return the query parameters used by the regional endpoints."""
        return {
            "longitude-min": f"{self.west}",
            "latitude-min": f"{self.south}",
            "longitude-max": f"{self.east}",
            "latitude-max": f"{self.north}",
        }


class PowerProvider(BaseProvider):
    """Adapter for the NASA POWER temporal API."""

    provider_name = "NASA_POWER"

    BASE_URL = "https://power.larc.nasa.gov"
    LANDING_PAGE = "https://power.larc.nasa.gov/"
    DOCUMENTATION_URL = "https://power.larc.nasa.gov/docs/services/api/"
    LICENSE_INFORMATION = "CC BY 4.0"
    ATTRIBUTION = (
        "The data was obtained from National Aeronautics and Space Administration "
        "(NASA) Langley Research Center's Prediction Of Worldwide Energy Resources "
        "(POWER) project funded through the NASA Earth Science Division."
    )

    DAILY_POINT_PATH = "/api/temporal/daily/point"
    DAILY_REGIONAL_PATH = "/api/temporal/daily/regional"
    MONTHLY_POINT_PATH = "/api/temporal/monthly/point"
    MONTHLY_REGIONAL_PATH = "/api/temporal/monthly/regional"
    CLIMATOLOGY_POINT_PATH = "/api/temporal/climatology/point"
    CLIMATOLOGY_REGIONAL_PATH = "/api/temporal/climatology/regional"

    DATASET_CODES = {
        DAILY: "POWER_AG_DAILY_POINT",
        MONTHLY: "POWER_AG_MONTHLY_POINT",
        CLIMATOLOGY: "POWER_AG_CLIMATOLOGY_POINT",
    }

    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        community: str = AG_COMMUNITY,
        user: str = "AgriSignal",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._base_url = base_url.rstrip("/")
        self._community = community
        self._user = user

    # --- configuration -------------------------------------------------------

    @property
    def base_url(self) -> str:
        """Base URL of the POWER service."""
        return self._base_url

    @property
    def community(self) -> str:
        """The POWER community used for requests (AG for agriculture)."""
        return self._community

    def _url(self, path: str) -> str:
        return f"{self._base_url}{path}"

    # --- discovery -----------------------------------------------------------

    def list_datasets(self) -> list[ProviderDataset]:
        """Return the POWER datasets this adapter can deliver."""
        daily_units = {
            code: parameter.units[DAILY]
            for code, parameter in POWER_PARAMETERS.items()
            if parameter.supports(DAILY)
        }
        monthly_units = {
            code: parameter.units[MONTHLY]
            for code, parameter in POWER_PARAMETERS.items()
            if parameter.supports(MONTHLY)
        }
        climatology_units = {
            code: parameter.units[CLIMATOLOGY]
            for code, parameter in POWER_PARAMETERS.items()
            if parameter.supports(CLIMATOLOGY)
        }
        common = {
            "provider": self.provider_name,
            "spatial_resolution": (
                "0.5 deg latitude x 0.625 deg longitude (meteorology); 1 deg x 1 deg (solar)"
            ),
            "documentation_url": self.DOCUMENTATION_URL,
            "license_information": self.LICENSE_INFORMATION,
            "attribution": self.ATTRIBUTION,
        }
        return [
            ProviderDataset(
                code=self.DATASET_CODES[DAILY],
                name="NASA POWER daily point data (AG community)",
                description=(
                    "Daily meteorological and solar reanalysis estimates for a single "
                    "WGS84 point, from the POWER native-resolution grid."
                ),
                temporal_resolution=DAILY,
                units=daily_units,
                parameters=tuple(code for code, p in POWER_PARAMETERS.items() if p.supports(DAILY)),
                **common,
            ),
            ProviderDataset(
                code=self.DATASET_CODES[MONTHLY],
                name="NASA POWER monthly and annual point data (AG community)",
                description=("Monthly aggregates and the annual value for a single WGS84 point."),
                temporal_resolution=MONTHLY,
                units=monthly_units,
                parameters=tuple(
                    code for code, p in POWER_PARAMETERS.items() if p.supports(MONTHLY)
                ),
                **common,
            ),
            ProviderDataset(
                code=self.DATASET_CODES[CLIMATOLOGY],
                name="NASA POWER climatology point data (AG community)",
                description=(
                    "Monthly and annual climatological normals (multi-year averages) "
                    "for a single WGS84 point."
                ),
                temporal_resolution=CLIMATOLOGY,
                units=climatology_units,
                parameters=tuple(
                    code for code, p in POWER_PARAMETERS.items() if p.supports(CLIMATOLOGY)
                ),
                **common,
            ),
        ]

    def discover_coverage(
        self,
        *,
        resolution: str = DAILY,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> ProviderCoverage:
        """Return the documented coverage of the POWER temporal API.

        POWER publishes no machine-readable coverage endpoint for point
        requests, so the documented limits are reported and the *observed*
        coverage is filled in from the response header during ingestion.
        """
        if resolution == DAILY:
            start_at = datetime(EARLIEST_DAILY_DATE.year, EARLIEST_DAILY_DATE.month, 1, tzinfo=UTC)
            notes = (
                "Meteorological parameters start 1981-01-01, solar parameters "
                "(ALLSKY_SFC_SW_DWN) start 1984-01-01. The upper end is near-real-time."
            )
        elif resolution == MONTHLY:
            start_at = datetime(1981, 1, 1, tzinfo=UTC)
            notes = "Monthly series start in 1981; solar parameters start in 1984."
        elif resolution == CLIMATOLOGY:
            start_at = datetime(DEFAULT_CLIMATOLOGY_START_YEAR, 1, 1, tzinfo=UTC)
            notes = (
                "The default precomputed climatology covers "
                f"{DEFAULT_CLIMATOLOGY_START_YEAR}-{DEFAULT_CLIMATOLOGY_END_YEAR}; the "
                "point endpoint accepts a custom period."
            )
        else:
            raise ProviderConfigurationError(f"unsupported POWER resolution: {resolution}")

        end_at = None
        if end_date:
            end_at = datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC)
        elif resolution == CLIMATOLOGY:
            end_at = datetime(DEFAULT_CLIMATOLOGY_END_YEAR, 12, 31, tzinfo=UTC)

        return ProviderCoverage(
            dataset_code=self.DATASET_CODES[resolution],
            temporal_resolution=resolution,
            start_at=start_at,
            end_at=end_at,
            spatial_resolution=(
                "0.5 deg latitude x 0.625 deg longitude (meteorology); 1 deg x 1 deg (solar)"
            ),
            sources=("MERRA2", "CERES_SYN1deg", "POWER"),
            status="available",
            notes=notes,
        )

    # --- retrieval -----------------------------------------------------------

    def fetch_observations(
        self,
        *,
        resolution: str = DAILY,
        latitude: float,
        longitude: float,
        parameters: Sequence[str],
        start_date: date | None = None,
        end_date: date | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
    ) -> ProviderResult:
        """Retrieve observations for one point (the generic entry point)."""
        if resolution == DAILY:
            if start_date is None or end_date is None:
                raise ProviderConfigurationError(
                    "daily POWER requests require both start_date and end_date"
                )
            return self.fetch_daily_point(
                latitude=latitude,
                longitude=longitude,
                start_date=start_date,
                end_date=end_date,
                parameters=parameters,
            )
        if resolution == MONTHLY:
            if start_year is None or end_year is None:
                raise ProviderConfigurationError(
                    "monthly POWER requests require both start_year and end_year"
                )
            return self.fetch_monthly_point(
                latitude=latitude,
                longitude=longitude,
                start_year=start_year,
                end_year=end_year,
                parameters=parameters,
            )
        if resolution == CLIMATOLOGY:
            if start_year is None or end_year is None:
                raise ProviderConfigurationError(
                    "climatology POWER requests require both start_year and end_year"
                )
            return self.fetch_climatology_point(
                latitude=latitude,
                longitude=longitude,
                start_year=start_year,
                end_year=end_year,
                parameters=parameters,
            )
        raise ProviderConfigurationError(f"unsupported POWER resolution: {resolution}")

    def fetch_daily_point(
        self,
        *,
        latitude: float,
        longitude: float,
        start_date: date,
        end_date: date,
        parameters: Sequence[str],
    ) -> ProviderResult:
        """Retrieve daily observations for one point."""
        validate_parameters(tuple(parameters), DAILY)
        self._validate_coordinates(latitude, longitude)
        if end_date < start_date:
            raise ProviderConfigurationError("end_date must not be before start_date")

        params = {
            "parameters": ",".join(parameters),
            "community": self._community,
            "latitude": f"{latitude}",
            "longitude": f"{longitude}",
            "start": start_date.strftime("%Y%m%d"),
            "end": end_date.strftime("%Y%m%d"),
            "format": "JSON",
            "user": self._user,
        }
        url = self._url(self.DAILY_POINT_PATH)
        payload, metadata = self._get_json(url, params)
        return self._parse_point_payload(
            payload,
            metadata=metadata,
            resolution=DAILY,
            parameters=tuple(parameters),
            url=url,
            params=params,
            period_start=datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC),
            period_end=datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC),
        )

    def fetch_monthly_point(
        self,
        *,
        latitude: float,
        longitude: float,
        start_year: int,
        end_year: int,
        parameters: Sequence[str],
    ) -> ProviderResult:
        """Retrieve monthly (and annual) aggregates for one point."""
        validate_parameters(tuple(parameters), MONTHLY)
        self._validate_coordinates(latitude, longitude)
        if end_year < start_year:
            raise ProviderConfigurationError("end_year must not be before start_year")

        params = {
            "parameters": ",".join(parameters),
            "community": self._community,
            "latitude": f"{latitude}",
            "longitude": f"{longitude}",
            "start": f"{start_year}",
            "end": f"{end_year}",
            "format": "JSON",
            "user": self._user,
        }
        url = self._url(self.MONTHLY_POINT_PATH)
        payload, metadata = self._get_json(url, params)
        return self._parse_point_payload(
            payload,
            metadata=metadata,
            resolution=MONTHLY,
            parameters=tuple(parameters),
            url=url,
            params=params,
            period_start=datetime(start_year, 1, 1, tzinfo=UTC),
            period_end=datetime(end_year + 1, 1, 1, tzinfo=UTC),
        )

    def fetch_climatology_point(
        self,
        *,
        latitude: float,
        longitude: float,
        parameters: Sequence[str],
        start_year: int | None = None,
        end_year: int | None = None,
    ) -> ProviderResult:
        """Retrieve climatological normals for one point."""
        validate_parameters(tuple(parameters), CLIMATOLOGY)
        self._validate_coordinates(latitude, longitude)
        if (start_year is None) != (end_year is None):
            raise ProviderConfigurationError("start_year and end_year must be provided together")

        params = {
            "parameters": ",".join(parameters),
            "community": self._community,
            "latitude": f"{latitude}",
            "longitude": f"{longitude}",
            "format": "JSON",
            "user": self._user,
        }
        if start_year is not None and end_year is not None:
            if end_year < start_year:
                raise ProviderConfigurationError("end_year must not be before start_year")
            params["start"] = f"{start_year}"
            params["end"] = f"{end_year}"
            period_start = datetime(start_year, 1, 1, tzinfo=UTC)
            period_end = datetime(end_year + 1, 1, 1, tzinfo=UTC)
        else:
            period_start = datetime(DEFAULT_CLIMATOLOGY_START_YEAR, 1, 1, tzinfo=UTC)
            period_end = datetime(DEFAULT_CLIMATOLOGY_END_YEAR + 1, 1, 1, tzinfo=UTC)

        url = self._url(self.CLIMATOLOGY_POINT_PATH)
        payload, metadata = self._get_json(url, params)
        return self._parse_point_payload(
            payload,
            metadata=metadata,
            resolution=CLIMATOLOGY,
            parameters=tuple(parameters),
            url=url,
            params=params,
            period_start=period_start,
            period_end=period_end,
        )

    def fetch_daily_regional(
        self,
        *,
        bounding_box: BoundingBox,
        start_date: date,
        end_date: date,
        parameter: str,
    ) -> ProviderResult:
        """Retrieve daily observations for a region (one parameter per request)."""
        validate_parameters((parameter,), DAILY)
        params = {
            "parameters": parameter,
            "community": self._community,
            "start": start_date.strftime("%Y%m%d"),
            "end": end_date.strftime("%Y%m%d"),
            "format": "JSON",
            "user": self._user,
            **bounding_box.as_params(),
        }
        url = self._url(self.DAILY_REGIONAL_PATH)
        payload, metadata = self._get_json(url, params)
        return self._parse_regional_payload(
            payload,
            metadata=metadata,
            resolution=DAILY,
            parameters=(parameter,),
            url=url,
            params=params,
            period_start=datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC),
            period_end=datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC),
        )

    # --- parsing -------------------------------------------------------------

    @staticmethod
    def _validate_coordinates(latitude: float, longitude: float) -> None:
        if not -90.0 <= latitude <= 90.0:
            raise ProviderConfigurationError(f"latitude out of range: {latitude}")
        if not -180.0 <= longitude <= 180.0:
            raise ProviderConfigurationError(f"longitude out of range: {longitude}")

    @staticmethod
    def _member(payload: Mapping[str, Any], key: str) -> Any:
        """Return a member of a POWER payload.

        The current API returns a **hybrid** GeoJSON shape: the data lives
        under ``properties.parameter`` while the metadata members (``header``,
        ``parameters``, ``messages``, ``times``) are siblings of ``properties``
        at the top level::

            {"type": "Feature",
             "geometry": {...},
             "properties": {"parameter": {"T2M": {...}}},
             "header": {...}, "parameters": {...}, "messages": [], "times": {...}}

        Both placements are accepted, with ``properties`` taking precedence, so
        a payload that nests everything under ``properties`` is parsed too.
        """
        properties = payload.get("properties")
        if isinstance(properties, Mapping) and key in properties:
            return properties[key]
        return payload.get(key)

    @classmethod
    def _metadata(cls, payload: Mapping[str, Any], key: str) -> Mapping[str, Any]:
        """Return a metadata member of a payload as a mapping."""
        value = cls._member(payload, key)
        return value if isinstance(value, Mapping) else {}

    @classmethod
    def _series(cls, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        """Return the parameter series of a payload."""
        value = cls._member(payload, "parameter")
        if not isinstance(value, Mapping):
            raise ProviderResponseError("NASA POWER response does not contain a 'parameter' series")
        return value

    def _parse_point_payload(
        self,
        payload: Mapping[str, Any],
        *,
        metadata: FetchMetadata,
        resolution: str,
        parameters: Sequence[str],
        url: str,
        params: Mapping[str, Any],
        period_start: datetime,
        period_end: datetime,
    ) -> ProviderResult:
        """Turn a POWER point response into observations plus provenance."""
        series = self._series(payload)
        header = self._metadata(payload, "header")
        parameter_meta = self._metadata(payload, "parameters")
        fill_value = float(header.get("fill_value", -999.0))
        warnings = self._collect_messages(payload)
        geometry = self._mapping(payload.get("geometry"))
        grid_elevation = self._extract_elevation(geometry)

        observations: list[ObservationValue] = []
        native_units: dict[str, str] = {}
        for code in parameters:
            values = series.get(code)
            if not isinstance(values, Mapping):
                warnings.append(f"parameter {code} is absent from the POWER response")
                continue
            meta = self._mapping(parameter_meta.get(code))
            native_unit = meta.get("units")
            if isinstance(native_unit, str):
                native_units[code] = native_unit
            unit = normalise_unit(native_unit if isinstance(native_unit, str) else None)
            catalogue = POWER_PARAMETERS.get(code)
            aggregation = catalogue.aggregation if catalogue else "mean"
            resolution_text = catalogue.spatial_resolution if catalogue else None
            long_name = meta.get("longname")

            for time_key, raw_value in values.items():
                observed_at, period_end_value, label = self._parse_time_key(
                    str(time_key), resolution, period_start, period_end
                )
                observation_type = self._observation_type(resolution, aggregation, label)
                quality_flags: dict[str, Any] = {
                    "source": header.get("sources", []),
                    "time_standard": header.get("time_standard"),
                    "native_unit": native_unit,
                    "aggregation": aggregation,
                    "from_cache": metadata.from_cache,
                }
                if resolution_text:
                    quality_flags["spatial_resolution"] = resolution_text
                if long_name:
                    quality_flags["long_name"] = long_name
                if grid_elevation is not None:
                    quality_flags["grid_elevation_m"] = grid_elevation
                if label:
                    quality_flags["period_label"] = label

                if raw_value is None or float(raw_value) == fill_value:
                    quality_flags["fill_value"] = fill_value
                    observations.append(
                        ObservationValue(
                            variable=code,
                            value=None,
                            unit=unit,
                            native_unit=native_unit if isinstance(native_unit, str) else None,
                            observed_at=observed_at,
                            period_end=period_end_value,
                            observation_type=observation_type,
                            quality_flags=quality_flags,
                            missing_data_reason="provider_fill_value",
                        )
                    )
                    continue

                observations.append(
                    ObservationValue(
                        variable=code,
                        value=float(raw_value),
                        unit=unit,
                        native_unit=native_unit if isinstance(native_unit, str) else None,
                        observed_at=observed_at,
                        period_end=period_end_value,
                        observation_type=observation_type,
                        quality_flags=quality_flags,
                    )
                )

        provenance = self._build_provenance(
            metadata=metadata,
            resolution=resolution,
            url=url,
            params=params,
            header=header,
            payload=payload,
            native_units=native_units,
            grid_elevation=grid_elevation,
        )
        coverage = self._coverage_from_header(
            resolution=resolution, header=header, period_start=period_start, period_end=period_end
        )
        return ProviderResult(
            observations=observations,
            provenance=provenance,
            coverage=coverage,
            warnings=warnings,
        )

    def _parse_regional_payload(
        self,
        payload: Mapping[str, Any],
        *,
        metadata: FetchMetadata,
        resolution: str,
        parameters: Sequence[str],
        url: str,
        params: Mapping[str, Any],
        period_start: datetime,
        period_end: datetime,
    ) -> ProviderResult:
        """Turn a POWER regional response into observations plus provenance."""
        features = payload.get("features")
        if not isinstance(features, Sequence):
            raise ProviderResponseError(
                "NASA POWER regional response does not contain a 'features' list"
            )
        header = self._metadata(payload, "header")
        parameter_meta = self._metadata(payload, "parameters")
        fill_value = float(header.get("fill_value", -999.0))
        warnings = self._collect_messages(payload)

        observations: list[ObservationValue] = []
        native_units: dict[str, str] = {}
        for feature in features:
            feature_map = self._mapping(feature)
            geometry = self._mapping(feature_map.get("geometry"))
            coordinates = geometry.get("coordinates")
            if not isinstance(coordinates, Sequence) or len(coordinates) < 2:
                continue
            longitude = float(coordinates[0])
            latitude = float(coordinates[1])
            elevation = float(coordinates[2]) if len(coordinates) > 2 else None
            feature_series = self._series(feature_map)
            feature_meta = self._mapping(parameter_meta.get(parameters[0]))

            for code in parameters:
                values = self._mapping(feature_series.get(code))
                meta = self._mapping(feature_meta)
                native_unit = meta.get("units")
                if isinstance(native_unit, str):
                    native_units.setdefault(code, native_unit)
                unit = normalise_unit(native_unit if isinstance(native_unit, str) else None)
                catalogue = POWER_PARAMETERS.get(code)
                aggregation = catalogue.aggregation if catalogue else "mean"

                for time_key, raw_value in values.items():
                    observed_at, period_end_value, label = self._parse_time_key(
                        str(time_key), resolution, period_start, period_end
                    )
                    quality_flags: dict[str, Any] = {
                        "latitude": latitude,
                        "longitude": longitude,
                        "native_unit": native_unit,
                        "aggregation": aggregation,
                        "source": header.get("sources", []),
                        "from_cache": metadata.from_cache,
                    }
                    if catalogue:
                        quality_flags["spatial_resolution"] = catalogue.spatial_resolution
                    if elevation is not None:
                        quality_flags["grid_elevation_m"] = elevation
                    if label:
                        quality_flags["period_label"] = label

                    if raw_value is None or float(raw_value) == fill_value:
                        quality_flags["fill_value"] = fill_value
                        observations.append(
                            ObservationValue(
                                variable=code,
                                value=None,
                                unit=unit,
                                native_unit=native_unit if isinstance(native_unit, str) else None,
                                observed_at=observed_at,
                                period_end=period_end_value,
                                observation_type=self._observation_type(
                                    resolution, aggregation, label
                                ),
                                quality_flags=quality_flags,
                                missing_data_reason="provider_fill_value",
                            )
                        )
                        continue

                    observations.append(
                        ObservationValue(
                            variable=code,
                            value=float(raw_value),
                            unit=unit,
                            native_unit=native_unit if isinstance(native_unit, str) else None,
                            observed_at=observed_at,
                            period_end=period_end_value,
                            observation_type=self._observation_type(resolution, aggregation, label),
                            quality_flags=quality_flags,
                        )
                    )

        provenance = self._build_provenance(
            metadata=metadata,
            resolution=resolution,
            url=url,
            params=params,
            header=header,
            payload=payload,
            native_units=native_units,
            grid_elevation=None,
        )
        coverage = self._coverage_from_header(
            resolution=resolution, header=header, period_start=period_start, period_end=period_end
        )
        return ProviderResult(
            observations=observations,
            provenance=provenance,
            coverage=coverage,
            warnings=warnings,
        )

    @staticmethod
    def _mapping(value: Any) -> Mapping[str, Any]:
        return value if isinstance(value, Mapping) else {}

    @staticmethod
    def _extract_elevation(geometry: Mapping[str, Any]) -> float | None:
        coordinates = geometry.get("coordinates")
        if isinstance(coordinates, Sequence) and len(coordinates) > 2:
            try:
                return float(coordinates[2])
            except (TypeError, ValueError):  # pragma: no cover - defensive
                return None
        return None

    @classmethod
    def _collect_messages(cls, payload: Mapping[str, Any]) -> list[str]:
        messages = cls._member(payload, "messages")
        if not isinstance(messages, Sequence) or isinstance(messages, str):
            return []
        collected: list[str] = []
        for message in messages:
            if isinstance(message, Mapping):
                text = message.get("message") or message.get("text")
                if isinstance(text, str):
                    collected.append(text)
            elif isinstance(message, str):
                collected.append(message)
        return collected

    @staticmethod
    def _parse_time_key(
        time_key: str, resolution: str, period_start: datetime, period_end: datetime
    ) -> tuple[datetime, datetime | None, str | None]:
        """Return (observed_at, period_end, label) for a POWER time key."""
        if resolution == DAILY:
            if len(time_key) != 8 or not time_key.isdigit():
                raise ProviderResponseError(f"unexpected daily time key: {time_key!r}")
            parsed = datetime.strptime(time_key, "%Y%m%d").replace(tzinfo=UTC)
            return parsed, parsed + _one_day(), None
        if resolution == MONTHLY:
            if len(time_key) != 6 or not time_key.isdigit():
                raise ProviderResponseError(f"unexpected monthly time key: {time_key!r}")
            year = int(time_key[:4])
            month = int(time_key[4:])
            if month == 13:  # annual aggregate, encoded as month 13
                start = datetime(year, 1, 1, tzinfo=UTC)
                return start, datetime(year + 1, 1, 1, tzinfo=UTC), "ANN"
            if not 1 <= month <= 12:
                raise ProviderResponseError(f"unexpected monthly time key: {time_key!r}")
            start = datetime(year, month, 1, tzinfo=UTC)
            days = calendar.monthrange(year, month)[1]
            return start, datetime(year, month, days, tzinfo=UTC) + _one_day(), None
        if resolution == CLIMATOLOGY:
            label = time_key.upper()
            if label not in MONTH_INDEX and label != "ANN":
                raise ProviderResponseError(f"unexpected climatology time key: {time_key!r}")
            return period_start, period_end, label
        raise ProviderResponseError(f"unsupported resolution: {resolution}")

    @staticmethod
    def _observation_type(resolution: str, aggregation: str, label: str | None) -> str:
        """Build the observation type, e.g. ``daily_mean`` or ``annual_total``."""
        if resolution == DAILY:
            return f"daily_{aggregation}"
        if resolution == MONTHLY:
            if label == "ANN":
                return f"annual_{aggregation}"
            return f"monthly_{aggregation}"
        if resolution == CLIMATOLOGY:
            if label == "ANN":
                return f"annual_climatology_{aggregation}"
            return f"monthly_climatology_{aggregation}"
        return f"{resolution}_{aggregation}"

    def _build_provenance(
        self,
        *,
        metadata: FetchMetadata,
        resolution: str,
        url: str,
        params: Mapping[str, Any],
        header: Mapping[str, Any],
        payload: Mapping[str, Any],
        native_units: Mapping[str, str],
        grid_elevation: float | None,
    ) -> Provenance:
        api = self._mapping(header.get("api"))
        extra: dict[str, Any] = {
            "api_version": api.get("version"),
            "api_name": api.get("name"),
            "title": header.get("title"),
            "sources": list(header.get("sources", []) or []),
            "time_standard": header.get("time_standard"),
            "fill_value": header.get("fill_value"),
            "from_cache": metadata.from_cache,
            "request_attempts": metadata.attempts,
            "community": self._community,
            "temporal_resolution": resolution,
        }
        if grid_elevation is not None:
            extra["grid_elevation_m"] = grid_elevation
        range_text = self._member(payload, "range") or header.get("range")
        if range_text:
            extra["climatology_range"] = range_text
        return Provenance(
            provider=self.provider_name,
            dataset_code=self.DATASET_CODES[resolution],
            collection=api.get("version"),
            landing_page=self.LANDING_PAGE,
            documentation_url=self.DOCUMENTATION_URL,
            license_information=self.LICENSE_INFORMATION,
            attribution=self.ATTRIBUTION,
            request_url=f"{url}?{urlencode(sorted(params.items()))}",
            retrieved_at=metadata.retrieved_at,
            source_timestamp=None,  # the API publishes no generation timestamp
            native_units=dict(native_units),
            extra=extra,
        )

    def _coverage_from_header(
        self,
        *,
        resolution: str,
        header: Mapping[str, Any],
        period_start: datetime,
        period_end: datetime,
    ) -> ProviderCoverage:
        """Build the observed coverage from the response header."""
        start = period_start
        end = period_end
        header_start = header.get("start")
        header_end = header.get("end")
        if isinstance(header_start, str) and len(header_start) == 8:
            start = datetime.strptime(header_start, "%Y%m%d").replace(tzinfo=UTC)
        if isinstance(header_end, str) and len(header_end) == 8:
            end = datetime.strptime(header_end, "%Y%m%d").replace(tzinfo=UTC)
        return ProviderCoverage(
            dataset_code=self.DATASET_CODES[resolution],
            temporal_resolution=resolution,
            start_at=start,
            end_at=end,
            spatial_resolution=(
                "0.5 deg latitude x 0.625 deg longitude (meteorology); 1 deg x 1 deg (solar)"
            ),
            sources=tuple(header.get("sources", []) or []),
            status="available",
            notes="Coverage observed in the NASA POWER response header.",
        )


def _one_day():
    """Return a one-day timedelta (kept as a helper for readability)."""
    from datetime import timedelta

    return timedelta(days=1)


def supported_parameters(resolution: str) -> Iterable[str]:
    """Return the parameter codes available at `resolution`."""
    return (code for code, parameter in POWER_PARAMETERS.items() if parameter.supports(resolution))


__all__ = [
    "BoundingBox",
    "CLIMATOLOGY_MONTHS",
    "PowerProvider",
    "get_parameter",
    "supported_parameters",
]
