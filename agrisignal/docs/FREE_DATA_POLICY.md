# Free-data policy and provider shortlist (Milestone 2 candidates)

- **Status:** Policy accepted; provider access facts verified against provider
  documentation on **2026-12-15**, with FIRMS re-verified on **2026-12-16**.
  **NASA POWER and NASA FIRMS are integrated** (adapters, catalogues and
  ingestion tasks live in `workers/ingestion/`); the remaining providers are
  still candidates and are *not* implemented.
- **Scope:** Which external data sources AgriSignal may depend on, what they
  cost, and what their limits are.
- **Integration status:** NASA POWER and NASA FIRMS have adapters. There are no
  stub or placeholder adapters for GIBS, Sentinel-2 or SMAP.

## 1. Principles

1. **"Free" never means "unlimited".** Every free source has a quota, a
   latency profile, a licence obligation, or a stability risk. Each source
   below records the limits we could verify, and where a quota is not
   published we say so rather than inventing a number.
2. **No mandatory paid service.** AgriSignal must run end-to-end with only
   free/open data and free infrastructure (see [ADR-0008](adr/0008-raster-storage.md)
   for the local-filesystem storage backend). A paid provider may be *offered*
   as an option, never required.
3. **Provenance is non-negotiable.** Every ingested value carries provider,
   dataset, acquisition time, units and quality (ADR-0011). A provider that
   cannot supply these is not usable.
4. **Attribution is a licence obligation, not a nicety.** Attribution strings
   are stored on the dataset record and shown in the UI.
5. **Access credentials never live in the repo.** Provider tokens are read
   from environment variables; `.env` is git-ignored and excluded from Docker
   build contexts.
6. **Verify before relying.** Quotas, endpoints and licence terms change.
   Anything in this document is a starting point to re-check at integration
   time, not a permanent guarantee.
7. **Respect the provider.** Requests are rate-limited by our client, cached
   where allowed, and scheduled no faster than the data's own update cadence.

## 2. Candidate providers (Milestone 2 shortlist)

### 2.1 NASA POWER — daily/sub-daily agro-meteorology (**integrated**)

| Aspect | Detail |
| --- | --- |
| Organisation | NASA Langley Research Center (POWER Project) |
| Data | Reanalysis-based solar and meteorological parameters (temperature, precipitation, humidity, wind, solar radiation, albedo) |
| Resolution | Grid-based and **per parameter family**: meteorology **0.5° lat × 0.625° lon** (~55 × 65 km), solar **1° × 1°** (~111 km), TEMPO albedo 0.02° (North America only) — coarse, regional, never field-scale |
| Temporal coverage | Meteorology from **1981-01-01**, solar from **1984-01-01**; the public hourly API starts **2001-01-01**; the default precomputed climatology covers **2001–2025** (the point endpoint accepts a custom period) |
| Temporal granularity | Daily, monthly (+ annual), climatology; hourly is published but **not ingested** in this milestone |
| Access | Public **REST API** — **no API key required**. The agricultural community is selected with `community=AG`. Also Data Access Viewer (DAV), GIS/Image Services, and a full datastore on AWS (paths changed in Data v10) |
| Quota | No numeric quota is published. HTTP 429 is defined and NASA states that excessive synchronous requests may be blocked. Limits that *are* published: **at most 20 parameters per point request**, **one parameter per regional request**, and a warning against requesting finer than ~0.5° (~50 km). Treat it as **rate-limited**: cache aggressively, batch requests, use regional requests instead of per-point calls, and back off on 429/5xx |
| Licence | **CC BY 4.0**. NASA requests that the POWER project is cited, including the service name, the version number and the date accessed |
| Known limitations | Coarse spatial resolution (≈50 km) — **not** suitable for plot-scale decisions; some parameters have shorter records than others; values are modelled/reanalysis, not in-situ measurements; missing values are the numeric fill value `-999.0` and must never be read as zero; the service publishes **no generation timestamp** |
| AgriSignal use | Regional context and trend baselines; GDD inputs at coarse resolution; **never** the sole basis for a plot-level warning |

Integration notes (verified against the live service on 2026-12-15): the
working climatology routes are `/api/temporal/climatology/point` and
`/api/temporal/climatology/regional` — the routes shown in parts of the
documentation (`/api/temporal/monthly/climatology/...`) answer **HTTP 404**.
`T2M_MAX` and `T2M_MIN` are **not** available hourly (HTTP 422) and `ALBEDO`
is **hourly-only** (also HTTP 422 elsewhere). The point response is a hybrid
GeoJSON document: the series sits under `properties.parameter` while `header`,
`parameters`, `messages` and `times` are siblings at the top level. Details:
[POWER_INTEGRATION.md](POWER_INTEGRATION.md).

Reference: [NASA POWER documentation](https://power.larc.nasa.gov/docs/) ·
[API getting started](https://power.larc.nasa.gov/docs/tutorials/api-getting-started/) ·
[Referencing guide](https://power.larc.nasa.gov/docs/referencing/)

### 2.2 NASA FIRMS — active fire detections (**integrated**)

| Aspect | Detail |
| --- | --- |
| Organisation | NASA LANCE / MODIS Rapid Response (EOSDIS) |
| Data | Fire-pixel detections from MODIS, VIIRS and Landsat, with raw confidence, brightness and FRP |
| Resolution | **1 km (MODIS)**, **375 m (VIIRS)**, **30 m (Landsat)**; these are not interchangeable |
| Temporal coverage | SP products are daily; NRT products are orbit-driven. RT/URT rows are removed when corresponding NRT data is processed or after six hours |
| Access | Requires a **free MAP_KEY**, read from `AGRISIGNAL_FIRMS_MAP_KEY`. The area endpoint is `/api/area/csv/{MAP_KEY}/{SOURCE}/{AREA_COORDINATES}/{DAY_RANGE}[/{DATE}]`; API version **4.3.0** was published when checked on 2026-12-16 |
| Request limits | Bounding box is `west,south,east,north` or `world`; `DAY_RANGE` is **1–5**. Nine sources are supported, including Landsat NRT for US/Canada only |
| Quota | **5000 transactions per 10-minute interval** per MAP_KEY. Large requests may count as multiple transactions. The client caches, rate-limits and backs off |
| Licence | NASA Earth Science open data policy; FIRMS attribution is stored with each detection |
| Known limitations | A detection is a pixel classified as fire, not a perimeter or proof that a farm burns. Cloud, gaps and sensor semantics matter. Confidence encodings differ; MODIS NRT percentages are not recategorised as VIIRS categories |
| AgriSignal use | Evidence-backed **proximity** alerts with distance, freshness and triggering observations. No wind, fire-spread or agricultural recommendation is inferred |

Integration details, deterministic identity, PostGIS behaviour and test tiers:
[FIRMS_INTEGRATION.md](FIRMS_INTEGRATION.md). No successful live retrieval is
claimed in the current environment because no valid MAP_KEY was supplied.

Reference: [FIRMS API](https://firms.modaps.eosdis.nasa.gov/api/) ·
[area service](https://firms.modaps.eosdis.nasa.gov/api/area/) ·
[MAP_KEY registration and limits](https://firms.modaps.eosdis.nasa.gov/api/map_key/)

### 2.3 NASA GIBS — global imagery browse tiles

| Aspect | Detail |
| --- | --- |
| Organisation | NASA EOSDIS (Global Imagery Browse Services) |
| Data | Near-real-time, global, map-projected imagery layers (true colour, corrected reflectance, fire/thermal layers) as rendered tiles |
| Resolution | Layer-dependent, roughly **250 m – 1 km** for common browse layers |
| Temporal coverage | Rolling near-real-time (hours to a day behind the source product); **not** an archive |
| Access | WMS / WMTS tile endpoints — **no API key** |
| Quota | No published numeric quota; treat as rate-limited shared infrastructure: cache tiles, request only the viewport/zoom needed, and cache on disk |
| Licence | NASA open data policy; attribution required |
| Known limitations | Tiles are **rendered products**, not analysis-ready rasters (no per-pixel QC, rescaled for display, sometimes sharpened); not suitable as the source of scientific indices; limited historical depth |
| AgriSignal use | Context/background imagery in the web UI; quick visual checks. **Not** a source of NDVI/EVI or any agronomic index |

Reference: [NASA GIBS](https://gibs.earthdata.nasa.gov/) (service endpoints and
layer lists must be re-checked at integration time — the landing page is
image-rendered and was not machine-readable at the time of writing)

### 2.4 Copernicus Data Space Ecosystem — Sentinel optical/radar

| Aspect | Detail |
| --- | --- |
| Organisation | EU Copernicus programme, operated by the CDSE consortium (ESA, T-Systems, CloudFerro, Sinergise, VITO, DLR, ACRI ST, Starion) |
| Data | Sentinel-1 (SAR), Sentinel-2 (MSI optical), Sentinel-3 and more, plus contributed/third-party data |
| Resolution | Sentinel-2: **10 m**, 20 m, 60 m bands (L2A surface reflectance); Sentinel-1: **10 m** pixel spacing with multi-look ground range products |
| Temporal coverage | Full mission archive since **2014** (Sentinel-1A) / **2015** (Sentinel-2A), plus NRT flows; revisit typically **5 days** with two satellites |
| Access | **Free and open** access. Browsing is open; downloading requires a **free account** (registration) and OAuth2 client credentials for the APIs. APIs: catalogue (OData/STAC), product download, **openEO**, Sentinel Hub APIs, JupyterLab, Data Workspace |
| Quota | Free accounts are subject to **per-account download/processing quotas** published by the platform (they are enforced and they change). Commercial processing capacity is sold by ecosystem partners, but it is **not required**. Treat free-tier throughput as finite: budget requests, use STAC to filter before downloading, and prefer openEO/Sentinel Hub for on-demand subsets |
| Licence | Copernicus **free and open data policy** (implemented as the Copernicus data licence); attribution required, no user registration needed for *use* of the data |
| Known limitations | Cloud cover (esp. in humid/tropical growing seasons); revisit gaps per orbit; large scene volumes — global backfill is storage- and time-expensive; atmospheric correction artefacts remain in L2A; quotas bite hardest exactly when you want global coverage |
| AgriSignal use | Field-scale vegetation indices (NDVI/EVI), crop condition, cloud-gap filling decisions, SAR-based moisture/structure signals |

Reference: [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/) ·
[APIs](https://dataspace.copernicus.eu/analyse/apis)

### 2.5 NASA SMAP — soil moisture

| Aspect | Detail |
| --- | --- |
| Organisation | NASA JPL / U.S. Dept. of Agriculture |
| Data | Surface soil moisture (top ~5 cm / 2 inches) from the SMAP radiometer |
| Resolution | **9 km** (L3 enhanced), ~36 km native swath for L1/L2 radar/radiometer products |
| Temporal coverage | Science operations from **April 2015** (launched Jan 2015). The **radar failed in early 2015** (≈3 months of radar science data); the radiometer continues, so the long record is radiometer-based |
| Temporal granularity | 2–3 day revisit design; L4 products at 3-hourly (UTC) cadence |
| Access | Via **NSIDC DAAC** (Earthdata Login required) and NASA Earthdata Cloud; also available through other NASA/partner services. Earthdata Login is free but mandatory |
| Quota | No published unlimited allowance — Earthdata services are rate-limited and throttled per account; bulk pulls of the multi-year archive are expensive. Download only the granules/area needed; cache locally |
| Licence | NASA open data policy; citation required |
| Known limitations | **9 km** resolution is far coarser than a field — usable for regional drought/irrigation context, not plot-level irrigation advice; dense vegetation degrades retrieval quality (documented quality flags); frozen ground and snow are masked; radar-era data is a short, separate segment |
| AgriSignal use | Regional soil-moisture context and drought indicators; input to water-balance reasoning at regional scale only |

Reference: [SMAP mission description](https://smap.jpl.nasa.gov/mission/description/) ·
[SMAP data products](https://smap.jpl.nasa.gov/data/)

## 3. Summary comparison

| Provider | Key | Resolution | Latency | Quota risk | Cost |
| --- | --- | --- | --- | --- | --- |
| NASA POWER | none | ~0.5° | daily/hourly | Unpublished rate limits | free |
| NASA FIRMS | free MAP_KEY | 375 m / 1 km | hours | **5000 tx / 10 min** | free |
| NASA GIBS | none | 250 m – 1 km | hours–1 day | Unpublished, tile service | free |
| Copernicus DS | free account | 10 m (S2) | days | Per-account download quotas | free |
| NASA SMAP | Earthdata Login | 9 km | 2–3 days | Throttled, no unlimited grant | free |

**Reading of this table:** resolution and latency differ by orders of
magnitude across providers, which is exactly why one observation table with
explicit resolution/coverage fields (ADR-0011) is required, and why no single
provider can be the sole basis for a farmer-facing warning.

## 4. Engagement rules for every provider

- Cache raw responses where the licence permits; do not re-fetch the same
  granule on every request.
- Request the smallest useful spatial/temporal window.
- Respect `Retry-After` and use exponential backoff (ADR-0010).
- Record the provider's own identifiers, timestamps, units and quality flags —
  do not silently re-map them.
- Record request-level provenance (endpoint, query, retrieval time) so an
  observation can be reproduced or audited.
- Never fabricate a fallback value: if the provider has no data, store an
  explicit missing/not-yet-available state (ADR-0011 §5).

## 5. Delivered and deferred

Delivered for POWER and FIRMS: live client implementations, mocked and
PostgreSQL/PostGIS integration tests, environment-only credential handling,
redacted provenance, response caching and client-side rate limiting. The FIRMS
live test is opt-in and requires an explicitly configured MAP_KEY.

Still deferred: GIBS, Sentinel-2 and SMAP clients; FIRMS auxiliary
missing-data/data-availability ingestion; and the decision on which providers
supply later risk scenarios. No GIBS implementation has begun.
