"""Catalogue of the NASA FIRMS products this adapter can request.

Product identifiers and service limits come from the official FIRMS
web-service documentation checked on 2026-12-16:

* ``https://firms.modaps.eosdis.nasa.gov/api/area/`` — the ``SOURCE`` values
  accepted by the area service, the bounding-box syntax, the ``DAY_RANGE``
  limit (1..5) and the ``DATE`` format;
* ``https://firms.modaps.eosdis.nasa.gov/api/kml_fire_footprints/`` — the
  native resolution of each sensor (MODIS 1 km, VIIRS 375 m, Landsat 30 m)
  and the note that real-time/ultra-real-time detections are removed once the
  matching near-real-time product is processed, or when they are older than
  six hours.

Confidence encodings were additionally verified against real area CSV
responses on 2026-12-18: MODIS SP/NRT returned numeric percentages, VIIRS
SP/NRT returned ``h``/``n``/``l``, and Landsat NRT returned ``H``/``M``/``L``.

Products are *not* interchangeable:

* MODIS has a 1 km footprint and a daily revisit,
* VIIRS has a 375 m footprint; the standard-processing (SP) product is daily
  while the near-real-time (NRT) product is published in 3-hour orbits. Both
  encode confidence as a single letter (``h``/``n``/``l``),
* Landsat is 30 m but only available for the United States and Canada and
  only as a near-real-time product; its confidence letters are
  ``H``/``M``/``L``.

The catalogue is deliberately data, not code: the adapter and the API read it
so that a product's semantics are never hard-coded in two places.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ConfidenceEncoding = Literal["word", "letter", "percentage"]

#: Native units of the documented FIRMS measurement columns.
FIRMS_UNITS: dict[str, str] = {
    "frp": "MW",
    "brightness": "K",
    "brightness_uncertainty": "K",
}


@dataclass(frozen=True)
class FirmsProduct:
    """One FIRMS product (the ``SOURCE`` argument of the area service)."""

    code: str
    name: str
    satellite: str
    instrument: str
    collection: str
    spatial_resolution_m: float
    revisit: str
    temporal_resolution: str
    confidence_encoding: ConfidenceEncoding
    confidence_levels: tuple[str, ...]
    near_real_time: bool
    area_coverage: str
    documentation_url: str
    notes: str

    @property
    def spatial_resolution(self) -> str:
        """Human-readable resolution, e.g. ``"375 m"``."""
        if self.spatial_resolution_m >= 1000:
            return f"{self.spatial_resolution_m / 1000:g} km"
        return f"{self.spatial_resolution_m:g} m"

    @property
    def dataset_code(self) -> str:
        """Stable dataset code used in ``datasets`` and in provenance."""
        return f"FIRMS_{self.code}"

    @property
    def units(self) -> dict[str, str]:
        """Native units of the measurements carried by this product."""
        return dict(FIRMS_UNITS)


_MODIS_NOTE = (
    "MODIS fire detections are reported on a 1 km grid and are available "
    "globally. Standard processing (SP) is the daily product; near real time "
    "(NRT) is published in 3-hour orbits. Both products report numeric 0-100 "
    "confidence, preserved raw rather than recategorised."
)
_VIIRS_NOTE = (
    "VIIRS fire detections are reported on a 375 m grid. The standard "
    "processing (SP) product is daily; the near real time (NRT) product is "
    "published in 3-hour orbits. Both encode confidence as a single letter "
    "(h = high, n = nominal, l = low)."
)

#: Every product accepted by the FIRMS area service.
FIRMS_PRODUCTS: dict[str, FirmsProduct] = {
    "MODIS_SP": FirmsProduct(
        code="MODIS_SP",
        name="MODIS Standard Processing active fire detections",
        satellite="Terra and Aqua",
        instrument="MODIS",
        collection="MODIS Collection 6.1",
        spatial_resolution_m=1000.0,
        revisit="daily",
        temporal_resolution="daily",
        confidence_encoding="percentage",
        confidence_levels=("0-100",),
        near_real_time=False,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_MODIS_NOTE,
    ),
    "MODIS_NRT": FirmsProduct(
        code="MODIS_NRT",
        name="MODIS near real time active fire detections",
        satellite="Terra and Aqua",
        instrument="MODIS",
        collection="MODIS Collection 6.1",
        spatial_resolution_m=1000.0,
        revisit="3-hourly (near real time)",
        temporal_resolution="3-hourly",
        confidence_encoding="percentage",
        confidence_levels=("0-100",),
        near_real_time=True,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=(
            "MODIS NRT fire detections use a 1 km footprint and a numeric "
            "0-100 confidence value. The raw value is preserved; it is not "
            "silently converted into a VIIRS-style confidence category."
        ),
    ),
    "VIIRS_SNPP_SP": FirmsProduct(
        code="VIIRS_SNPP_SP",
        name="VIIRS Suomi-NPP standard processing active fire detections",
        satellite="Suomi NPP",
        instrument="VIIRS",
        collection="VNP14IMG",
        spatial_resolution_m=375.0,
        revisit="daily",
        temporal_resolution="daily",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=False,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "VIIRS_SNPP_NRT": FirmsProduct(
        code="VIIRS_SNPP_NRT",
        name="VIIRS Suomi-NPP near real time active fire detections",
        satellite="Suomi NPP",
        instrument="VIIRS",
        collection="VNP14IMG",
        spatial_resolution_m=375.0,
        revisit="3-hourly (near real time)",
        temporal_resolution="3-hourly",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=True,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "VIIRS_NOAA20_SP": FirmsProduct(
        code="VIIRS_NOAA20_SP",
        name="VIIRS NOAA-20 standard processing active fire detections",
        satellite="NOAA-20",
        instrument="VIIRS",
        collection="VJ114IMG",
        spatial_resolution_m=375.0,
        revisit="daily",
        temporal_resolution="daily",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=False,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "VIIRS_NOAA20_NRT": FirmsProduct(
        code="VIIRS_NOAA20_NRT",
        name="VIIRS NOAA-20 near real time active fire detections",
        satellite="NOAA-20",
        instrument="VIIRS",
        collection="VJ114IMG",
        spatial_resolution_m=375.0,
        revisit="3-hourly (near real time)",
        temporal_resolution="3-hourly",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=True,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "VIIRS_NOAA21_SP": FirmsProduct(
        code="VIIRS_NOAA21_SP",
        name="VIIRS NOAA-21 standard processing active fire detections",
        satellite="NOAA-21",
        instrument="VIIRS",
        collection="VJ214IMG",
        spatial_resolution_m=375.0,
        revisit="daily",
        temporal_resolution="daily",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=False,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "VIIRS_NOAA21_NRT": FirmsProduct(
        code="VIIRS_NOAA21_NRT",
        name="VIIRS NOAA-21 near real time active fire detections",
        satellite="NOAA-21",
        instrument="VIIRS",
        collection="VJ214IMG",
        spatial_resolution_m=375.0,
        revisit="3-hourly (near real time)",
        temporal_resolution="3-hourly",
        confidence_encoding="letter",
        confidence_levels=("h", "n", "l"),
        near_real_time=True,
        area_coverage="global",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=_VIIRS_NOTE,
    ),
    "LANDSAT_NRT": FirmsProduct(
        code="LANDSAT_NRT",
        name="Landsat near real time active fire detections",
        satellite="Landsat 8 and Landsat 9",
        instrument="OLI and TIRS",
        collection="Landsat Collection 2",
        spatial_resolution_m=30.0,
        revisit="16-day (near real time)",
        temporal_resolution="near real time",
        confidence_encoding="letter",
        confidence_levels=("h", "m", "l"),
        near_real_time=True,
        area_coverage="United States and Canada only",
        documentation_url="https://firms.modaps.eosdis.nasa.gov/api/area/",
        notes=(
            "Landsat detections have a 30 m footprint but FIRMS serves them for "
            "the United States and Canada only, and only as a near real time "
            "product."
        ),
    ),
}

#: The product used when a request does not name one.
DEFAULT_PRODUCT = "VIIRS_SNPP_NRT"

#: Products that cover the whole globe.
GLOBAL_PRODUCTS: tuple[str, ...] = tuple(
    code for code, product in FIRMS_PRODUCTS.items() if product.area_coverage == "global"
)


def get_product(code: str) -> FirmsProduct:
    """Return one product by code.

    Raises:
        KeyError: when the code is not a documented FIRMS product.
    """
    return FIRMS_PRODUCTS[code]


def normalise_confidence(value: str | None, product: FirmsProduct) -> str | None:
    """Map a provider confidence value onto ``low`` / ``nominal`` / ``high``.

    Live area responses use numeric percentages for MODIS SP/NRT, the single
    letters ``l`` / ``n`` / ``h`` for VIIRS SP/NRT, and ``L`` / ``M`` / ``H``
    for Landsat NRT. Landsat's medium category maps to AgriSignal's ``nominal``
    vocabulary. The raw provider value is always preserved separately. A
    percentage is not silently converted into a category. Word values remain
    accepted for compatibility with previously supported payload shapes.
    """
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    lowered = raw.lower()
    if lowered in {"low", "nominal", "high"}:
        return lowered
    if lowered in {"l", "n", "m", "h"}:
        return {"l": "low", "n": "nominal", "m": "nominal", "h": "high"}[lowered]
    # Some NRT payloads combine the word and the letter, e.g. "nominal h".
    first = lowered.split()[0] if lowered.split() else ""
    if first in {"low", "nominal", "high"}:
        return first
    if first in {"l", "n", "m", "h"}:
        return {"l": "low", "n": "nominal", "m": "nominal", "h": "high"}[first]
    return None
