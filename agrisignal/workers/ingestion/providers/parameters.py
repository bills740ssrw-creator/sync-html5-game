"""NASA POWER parameter metadata.

Separated from the ingestion code on purpose: the catalogue describes *what*
the provider publishes, while the adapter describes *how* to fetch it.

Every entry was verified against the official NASA POWER documentation and the
live API on **2026-12-15**:

* the Manager parameter catalogue
  (``/api/system/manager/parameters?community=AG&temporal=...``),
* live temporal API responses for the agricultural (``AG``) community.

Parameters are **not** assumed to exist at every temporal resolution:

* ``T2M_MAX`` and ``T2M_MIN`` are rejected by the API with HTTP 422 for hourly
  requests;
* ``ALBEDO`` is hourly-only (it comes from TEMPO, which covers North America),
  and the daily/monthly/climatology endpoints reject it with HTTP 422.

Spatial resolution is per parameter family, not per dataset: POWER keeps each
parameter's native source resolution. Meteorological parameters use a
0.5 deg x 0.625 deg grid (about 55 x 65 km at the equator), solar parameters a
1 deg x 1 deg grid (about 111 km), and ALBEDO a 0.02 deg grid (about 2 km,
North America only).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

HOURLY = "hourly"
DAILY = "daily"
MONTHLY = "monthly"
CLIMATOLOGY = "climatology"

#: All temporal resolutions the POWER temporal API exposes.
ALL_RESOLUTIONS = (HOURLY, DAILY, MONTHLY, CLIMATOLOGY)

#: Parameters verified as available for the agricultural (AG) community.
AG_COMMUNITY = "AG"

#: Native grid description per parameter family.
METEOROLOGY_RESOLUTION = "0.5 deg latitude x 0.625 deg longitude (~55 x 65 km)"
SOLAR_RESOLUTION = "1 deg x 1 deg (~111 km)"
TEMPO_RESOLUTION = "0.02 deg x 0.02 deg (~2 km, North America only)"


@dataclass(frozen=True)
class PowerParameter:
    """Metadata for one POWER parameter."""

    code: str
    long_name: str
    units: Mapping[str, str]
    resolutions: frozenset[str]
    aggregation: str
    spatial_resolution: str
    source: str
    notes: str = ""

    def supports(self, resolution: str) -> bool:
        """Return True when the parameter is available at `resolution`."""
        return resolution in self.resolutions

    def unit_for(self, resolution: str) -> str | None:
        """Return the native unit at `resolution`, if known."""
        return self.units.get(resolution)


def _parameter(
    *,
    code: str,
    long_name: str,
    units: Mapping[str, str],
    resolutions: Iterable[str],
    aggregation: str,
    spatial_resolution: str,
    source: str,
    notes: str = "",
) -> PowerParameter:
    """Build one catalogue entry from the verified POWER documentation."""
    return PowerParameter(
        code=code,
        long_name=long_name,
        units=MappingProxyType(dict(units)),
        resolutions=frozenset(resolutions),
        aggregation=aggregation,
        spatial_resolution=spatial_resolution,
        source=source,
        notes=notes,
    )


#: The verified POWER parameter catalogue (AG community).
POWER_PARAMETERS: Mapping[str, PowerParameter] = MappingProxyType(
    {
        parameter.code: parameter
        for parameter in (
            _parameter(
                code="T2M",
                long_name="Temperature at 2 Meters",
                units={DAILY: "C", MONTHLY: "C", CLIMATOLOGY: "C", HOURLY: "C"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="T2M_MAX",
                long_name="Temperature at 2 Meters Maximum",
                units={DAILY: "C", MONTHLY: "C", CLIMATOLOGY: "C"},
                resolutions=frozenset({DAILY, MONTHLY, CLIMATOLOGY}),
                aggregation="max",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
                notes="Not available hourly — the API rejects it with HTTP 422.",
            ),
            _parameter(
                code="T2M_MIN",
                long_name="Temperature at 2 Meters Minimum",
                units={DAILY: "C", MONTHLY: "C", CLIMATOLOGY: "C"},
                resolutions=frozenset({DAILY, MONTHLY, CLIMATOLOGY}),
                aggregation="min",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
                notes="Not available hourly — the API rejects it with HTTP 422.",
            ),
            _parameter(
                code="PRECTOTCORR",
                long_name="Precipitation Corrected",
                units={
                    DAILY: "mm/day",
                    MONTHLY: "mm/day",
                    CLIMATOLOGY: "mm/day",
                    HOURLY: "mm/hour",
                },
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="total",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
                notes="Prefer the units reported in the live response (hourly is mm/hour).",
            ),
            _parameter(
                code="RH2M",
                long_name="Relative Humidity at 2 Meters",
                units={DAILY: "%", MONTHLY: "%", CLIMATOLOGY: "%", HOURLY: "%"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="WS2M",
                long_name="Wind Speed at 2 Meters",
                units={DAILY: "m/s", MONTHLY: "m/s", CLIMATOLOGY: "m/s", HOURLY: "m/s"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="ALLSKY_SFC_SW_DWN",
                long_name="All Sky Surface Shortwave Downward Irradiance",
                units={
                    DAILY: "MJ/m^2/day",
                    MONTHLY: "MJ/m^2/day",
                    CLIMATOLOGY: "MJ/m^2/day",
                    HOURLY: "MJ/hr",
                },
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="total",
                spatial_resolution=SOLAR_RESOLUTION,
                source="CERES_SYN1deg",
                notes="Solar parameters start in 1984 and use a 1 deg grid.",
            ),
            _parameter(
                code="T2MDEW",
                long_name="Dew/Frost Point at 2 Meters",
                units={DAILY: "C", MONTHLY: "C", CLIMATOLOGY: "C", HOURLY: "C"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="QV2M",
                long_name="Specific Humidity at 2 Meters",
                units={DAILY: "g/kg", MONTHLY: "g/kg", CLIMATOLOGY: "g/kg", HOURLY: "g/kg"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="WS10M",
                long_name="Wind Speed at 10 Meters",
                units={DAILY: "m/s", MONTHLY: "m/s", CLIMATOLOGY: "m/s", HOURLY: "m/s"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="PS",
                long_name="Surface Pressure",
                units={DAILY: "kPa", MONTHLY: "kPa", CLIMATOLOGY: "kPa", HOURLY: "kPa"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="TS",
                long_name="Earth Skin Temperature",
                units={DAILY: "C", MONTHLY: "C", CLIMATOLOGY: "C", HOURLY: "C"},
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="mean",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="EVPTRNS",
                long_name="Evapotranspiration Energy Flux",
                units={
                    DAILY: "MJ/m^2/day",
                    MONTHLY: "MJ/m^2/day",
                    CLIMATOLOGY: "MJ/m^2/day",
                    HOURLY: "MJ/hr",
                },
                resolutions=frozenset(ALL_RESOLUTIONS),
                aggregation="total",
                spatial_resolution=METEOROLOGY_RESOLUTION,
                source="MERRA2",
            ),
            _parameter(
                code="ALBEDO",
                long_name="Surface Albedo",
                units={HOURLY: "1"},
                resolutions=frozenset({HOURLY}),
                aggregation="mean",
                spatial_resolution=TEMPO_RESOLUTION,
                source="TEMPO",
                notes=(
                    "Hourly only — the daily/monthly/climatology endpoints reject it "
                    "with HTTP 422. Derived from TEMPO, which covers North America."
                ),
            ),
        )
    }
)

#: Parameters requested by default for daily ingestion (all verified for AG).
DEFAULT_DAILY_PARAMETERS: tuple[str, ...] = (
    "T2M",
    "T2M_MAX",
    "T2M_MIN",
    "PRECTOTCORR",
    "RH2M",
    "WS2M",
    "ALLSKY_SFC_SW_DWN",
)

#: POWER publishes at most 20 parameters per point request.
MAX_PARAMETERS_PER_POINT_REQUEST = 20


def parameters_for(resolution: str) -> tuple[str, ...]:
    """Return the parameter codes available at `resolution`, in catalogue order."""
    return tuple(
        code for code, parameter in POWER_PARAMETERS.items() if parameter.supports(resolution)
    )


def get_parameter(code: str) -> PowerParameter:
    """Return the catalogue entry for `code`."""
    try:
        return POWER_PARAMETERS[code]
    except KeyError as exc:
        raise KeyError(f"unknown NASA POWER parameter: {code}") from exc


def validate_parameters(codes: tuple[str, ...], resolution: str) -> None:
    """Raise when a parameter is unknown or unavailable at `resolution`."""
    if len(codes) > MAX_PARAMETERS_PER_POINT_REQUEST:
        raise ValueError(
            f"NASA POWER accepts at most {MAX_PARAMETERS_PER_POINT_REQUEST} parameters "
            f"per point request, got {len(codes)}"
        )
    for code in codes:
        try:
            parameter = get_parameter(code)
        except KeyError as exc:
            raise ValueError(f"unknown NASA POWER parameter: {code}") from exc
        if not parameter.supports(resolution):
            raise ValueError(
                f"NASA POWER parameter {code} is not available at {resolution} resolution"
            )


#: Canonical unit vocabulary used by AgriSignal. The native provider unit is
#: always preserved in the observation provenance.
UNIT_NORMALISATION: Mapping[str, str] = MappingProxyType(
    {
        "C": "degC",
        "%": "percent",
        "mm/day": "mm/day",
        "mm/hour": "mm/hour",
        "m/s": "m/s",
        "MJ/m^2/day": "MJ/m2/day",
        "MJ/m^2/day ": "MJ/m2/day",
        "MJ/hr": "MJ/hr",
        "g/kg": "g/kg",
        "kPa": "kPa",
        "1": "dimensionless",
    }
)


def normalise_unit(native_unit: str | None) -> str | None:
    """Map a provider unit onto the AgriSignal unit vocabulary."""
    if native_unit is None:
        return None
    cleaned = native_unit.strip()
    return UNIT_NORMALISATION.get(cleaned, cleaned)
