# Data Sources

External data for AgriSignal. **NASA POWER and NASA FIRMS are integrated
(Milestone 2)**; every other source below is still the design contract future
ingestion work must follow. Specifications below are the providers' *published*
figures and must be
re-verified against official documentation at integration time (products
change; e.g. Sentinel-1B failed in December 2021 and its return is not
guaranteed).

> **Access, quota and licence shortlist:** the candidate providers for M2 —
> NASA POWER, NASA FIRMS, NASA GIBS, the Copernicus Data Space Ecosystem and
> NASA SMAP — are documented with their verified access requirements, quotas,
> resolution, temporal coverage, licensing and limitations in
> [FREE_DATA_POLICY.md](FREE_DATA_POLICY.md). "Free" there never means
> "unlimited".

## 0. Integrated: NASA POWER

| Product | Use | Spatial | Temporal | Notes |
| --- | --- | --- | --- | --- |
| NASA POWER (AG community) | meteorological and solar context per field | 0.5° lat × 0.625° lon (meteorology), 1° × 1° (solar) | daily, monthly, climatology | No API key; reanalysis, **not** a forecast and **not** ground truth at the field |

* Adapter: `workers/ingestion/providers/power.py`; parameter catalogue:
  `workers/ingestion/providers/parameters.py`.
* Full reference, including the verified parameter table, the response shape
  confirmed against the live service and the reliability behaviour:
  [POWER_INTEGRATION.md](POWER_INTEGRATION.md).
* Every stored value carries provider, dataset, collection/API version,
  request URL, retrieval timestamp, native unit, time standard and grid
  elevation — the `-999.0` fill value becomes an explicit missing observation,
  never a zero.
* GIBS, Sentinel-2 and SMAP are not implemented, and no placeholder adapter
  exists for them.
* POWER point series are **not** converted into raster files: a point
  observation has no raster representation, and manufacturing one would
  fabricate spatial detail the product does not contain.

## 0.1 Integrated: NASA FIRMS active fire detections (M2.3)

| Product family | Use | Native footprint | Product cadence | Coverage |
| --- | --- | --- | --- | --- |
| MODIS SP/NRT | active-fire pixel detections | 1 km | SP daily; NRT orbit-driven | Global |
| VIIRS SNPP/NOAA-20/NOAA-21 SP/NRT | active-fire pixel detections | 375 m | SP daily; NRT orbit-driven | Global |
| Landsat NRT | active-fire pixel detections | 30 m | NRT; 16-day per-satellite revisit | US and Canada only |

* Adapter: `workers/ingestion/providers/firms.py`; product-specific semantics:
  `workers/ingestion/providers/firms_products.py`.
* Access needs a free `AGRISIGNAL_FIRMS_MAP_KEY`; published quota is 5,000
  transactions per key per 10 minutes. The key is redacted from provenance,
  logs, errors and cache keys.
* Nine products are supported. Acquisition timestamps, raw confidence,
  measurements, native units, quality flags and redacted request provenance are
  retained; missing numbers remain null.
* PostGIS geography indexes support metre-based distance and `ST_DWithin`
  filtering against actual farm polygons. Duplicate ingestion uses a documented
  deterministic key because the area CSV response has no stable row id.
* A detection is a satellite pixel classified as fire, **not** a perimeter or
  proof that a field is burning. Alerts report proximity only; no wind, spread,
  damage or agronomic prediction is generated.
* Full reference, live-verification counts and live-test instructions:
  [FIRMS_INTEGRATION.md](FIRMS_INTEGRATION.md). Real MODIS, VIIRS and Landsat
  responses were retrieved and parsed successfully on 2026-12-18.

## 1. Planned integrations

### NASA (Earthdata)

| Product | Use | Spatial | Temporal | Notes |
| --- | --- | --- | --- | --- |
| MODIS (Terra/Aqua) | vegetation indices fallback, LST | 250 m (bands 1–2), 500 m, 1 km | daily (each satellite) | Long archive (2000–); QC layers mandatory |
| VIIRS (SNPP/NOAA-20) | vegetation indices continuation of MODIS | 375 m / 750 m | daily | Successor path for MODIS |
| Landsat 8/9 (OLI/TIRS) | high-resolution crop monitoring | 30 m multispectral | 16 days each (8 combined) | Cloud cover limits tropical regions |
| GPM IMERG | precipitation for water balance | 0.1° (~10 km) | 30 min | Early run ~4 h latency; late/final runs more accurate |
| SMAP (L4) | soil moisture | 9 km enhanced products | 3-day composites | Native radiometer footprint is coarser |

Access: NASA Earthdata Login + API token. Credentials come exclusively from
environment variables (`EARTHDATA_TOKEN`, see `.env.example`).

### Copernicus (ESA / ECMWF)

| Product | Use | Spatial | Temporal | Notes |
| --- | --- | --- | --- | --- |
| Sentinel-2 MSI (L2A) | primary vegetation indices (NDVI, EVI…) | 10/20/60 m | 5 days (2 satellites) | Cloud masking via SCL; scene size 100×100 km |
| Sentinel-1 SAR (IW GRD) | cloud-penetrating observation, soil moisture proxies | ~10 m | 6–12 days per satellite | S1B outage shows single-satellite risk |
| ERA5 / ERA5-Land (CDS) | reanalysis temperature, ET₀ inputs | ~31 km / ~9–10 km | hourly | Several days' latency; verify at integration |
| CLMS (e.g. HRVPP) | seasonal vegetation parameters | 10–20 m | dekadal | Adds pre-computed biophysical parameters |

Access: Copernicus Data Space Ecosystem + Climate Data Store accounts; keys
via environment variables only (`.env.example` placeholders exist).

### Considered (not committed)

- **CHIRPS** (UCSB Climate Hazards Center / USGS): 0.05° long-archive
  precipitation, valuable for drought monitoring in data-sparse regions.
- **Open-Meteo**: free met API suitable for prototyping only — not a provenance
  grade suitable for advisories until its upstream model lineage is recorded.
- **National met services & station feeds**: highest-quality ground truth;
  licensing varies country by country — evaluate per deployment region.

## 2. Licensing considerations

- **NASA**: generally free and open (U.S. public-domain / open-licence
  terms); attribution of the specific product and provider required.
- **Copernicus Sentinel data**: free under the Copernicus data licence terms
  with attribution requirements; ERA5 under CC-BY 4.0 (attribution).
- **CHIRPS**: public domain (USGS/UCSB); confirm per release.
- Rules for the codebase:
  1. Record the licence string with every `SourceRef` (provenance type) once
     ingestion lands.
  2. Redistribution terms (e.g. whether raw pixels vs. derived indices may be
     served) must be checked per product before any public API exposes data.
  3. Advisories never re-publish raw provider data; they reference derived,
     attributed results.

## 3. Resolution and temporal limitations (design constraints)

1. **Mixed resolutions.** 10 m (Sentinel-2) to ~31 km (ERA5) coexist in one
   model chain. All comparisons happen with explicit geometry + timestamps,
   never by naive pixel matching.
2. **Non-uniform revisit.** Cloud gaps (optical), satellite outages and
   orbital drift mean coverage is irregular in space and time. The platform
   stores per-location coverage metadata and treats "no observation" as a
   first-class state.
3. **Latency.** Near-real-time (IMERG early) vs. days (ERA5-Land) vs. months
   (L2A reprocessing) must be visible in quality metadata; advisories state
   the age of the data they rely on.
4. **Geographic inequality.** Wet-tropical and high-latitude zones have
   systematically different optical coverage than arid zones; SAR and radar
   fill gaps but with different interpretation. Models must declare their
   applicability domain instead of silently extrapolating.

## 4. Data provenance requirements (binding for all ingestion code)

Every stored value derived from an external source carries
`shared_types.ObservationMetadata`:

- `SourceRef` — provider, dataset, collection/version, landing page (licence).
- `observed_at` — the phenomenon's UTC timestamp (from the provider, never
  inferred from download time).
- `ingested_at` — platform ingestion timestamp.
- `units` — per-variable unit symbols; unit conversion happens in exactly one
  normalisation layer with tests.
- `quality` — normalised flag + provider-native QC value preserved verbatim.

Provider adapters live behind the ingestion provider abstraction (ADR-003) so
any source can be replaced or added without touching scientific code. No
endpoint or worker may fetch provider data directly with ad-hoc HTTP calls.
