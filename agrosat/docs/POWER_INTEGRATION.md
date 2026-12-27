# NASA POWER Integration

Reference for the only provider adapter implemented in Milestone 2. Everything
below was checked against the repository code **and** against the live NASA
POWER service on **2026-12-15**; the verification date is stated wherever a
live value is quoted.

- Adapter: `workers/ingestion/providers/power.py`
- Parameter catalogue: `workers/ingestion/providers/parameters.py`
- Shared provider contract: `workers/ingestion/providers/base.py`
- Reliability helpers: `workers/ingestion/providers/cache.py`,
  `workers/ingestion/providers/rate_limit.py`,
  `workers/ingestion/providers/errors.py`
- Job orchestration: `workers/ingestion/tasks.py`, `apps/api/app/services/ingestion.py`
- HTTP surface: `apps/api/app/api/routes/ingestion.py`

## 1. What NASA POWER is — and what it is not

POWER (Prediction Of Worldwide Energy Resources) is the NASA Langley Research
Center project that publishes **analysis-ready, reanalysis-based** solar and
meteorological data over the globe. AgroSat uses the **agricultural
community** (`community=AG`), which exposes the agronomically relevant subset
of the parameters.

The underlying sources are:

| Data family | Source | Notes |
| --- | --- | --- |
| Meteorology | **MERRA-2** reanalysis, extended near real time by **GEOS-IT** | GEOS-IT continues the MERRA-2 record at low latency and is generally ready within about two days; MERRA-2 itself is typically updated every several months |
| Solar radiation | **CERES SYN1deg** and **SRB** (GEWEX SRB R4-IP), with CERES FLASHFlux near real time | POWER serves these at their native 1° grid |
| Surface albedo | **TEMPO** (V04 Level 3 support data) | Hourly only, and limited to North America |

Sources: [meteorological data sources](https://power.larc.nasa.gov/docs/methodology/data/sources_meteorology/) ·
[energy flux data sources](https://power.larc.nasa.gov/docs/methodology/data/sources_fluxes/) ·
[FAQs](https://power.larc.nasa.gov/docs/faqs/).

**POWER is not a forecast.** The values are reanalysis/assimilation estimates and
near-real-time continuations of them, not predictions.

**POWER is not ground truth.** A point request returns the value of the native
grid cell that contains the requested coordinate. The grid cells are roughly
50 km across, so a "point" observation describes a large area — it is *not* a
measurement at the field, and it must never be presented as one.

Native resolution is **per parameter family**, not per dataset:

| Family | Native grid | Approximate size |
| --- | --- | --- |
| Meteorology | 0.5° latitude × 0.625° longitude | ~55 × 65 km |
| Solar | 1° × 1° | ~111 km |
| TEMPO albedo | 0.02° × 0.02° | ~2 km, North America only |

## 2. Endpoints implemented

Base URL: `https://power.larc.nasa.gov`. **No API key is required** — the
public temporal API is open, and AgroSat stores no POWER credential.

The adapter declares and uses six temporal routes:

| Route | Method in the adapter | Required query parameters |
| --- | --- | --- |
| `/api/temporal/daily/point` | `fetch_daily_point()` | `parameters`, `community`, `latitude`, `longitude`, `start` (`YYYYMMDD`), `end` (`YYYYMMDD`), `format=JSON`, `user` |
| `/api/temporal/daily/regional` | `fetch_daily_regional()` | `parameters` (exactly one), `community`, `longitude-min`, `latitude-min`, `longitude-max`, `latitude-max`, `start`, `end`, `format=JSON`, `user` |
| `/api/temporal/monthly/point` | `fetch_monthly_point()` | `parameters`, `community`, `latitude`, `longitude`, `start` (`YYYY`), `end` (`YYYY`), `format=JSON`, `user` |
| `/api/temporal/monthly/regional` | path constant `MONTHLY_REGIONAL_PATH` | same as daily regional, with `start`/`end` as years |
| `/api/temporal/climatology/point` | `fetch_climatology_point()` | `parameters`, `community`, `latitude`, `longitude`, `format=JSON`, `user`; optional `start`/`end` years (both or neither) |
| `/api/temporal/climatology/regional` | path constant `CLIMATOLOGY_REGIONAL_PATH` | same as daily regional, without `start`/`end` |

Two route facts that are easy to get wrong and were confirmed live:

- The **working** climatology routes are `/api/temporal/climatology/point` and
  `/api/temporal/climatology/regional`. The routes shown in parts of the
  NASA documentation (`/api/temporal/monthly/climatology/point`,
  `/api/temporal/monthly/climatology/regional`) answer **HTTP 404**.
- The monthly endpoint returns both the monthly series and the annual
  aggregate, and the annual value is encoded as month `13` in the time key.

The generic entry point `fetch_observations()` dispatches on a `resolution`
argument (`daily`, `monthly`, `climatology`) to the matching point method.

## 3. Request limits and coverage

| Limit | Value | Where it comes from |
| --- | --- | --- |
| Parameters per point request | **20** maximum | NASA API docs; enforced client-side by `MAX_PARAMETERS_PER_POINT_REQUEST` |
| Parameters per regional request | **1** exactly | NASA API docs; a live 2-parameter regional request answered HTTP 422 |
| Earliest daily date (meteorology) | **1981-01-01** | NASA docs and live API (a 1980-12-31 request answers HTTP 422: "The data starts at 1981/01/01") |
| Earliest daily date (solar) | **1984-01-01** | NASA docs and live API (a 1983 solar-only request answers HTTP 422: "radiation parameters are not available until 1984-1-1") |
| Public hourly API start | **2001-01-01** | Live API: an hourly request for 1981 answers HTTP 422, "The data starts at 2001/01/01" |
| Default precomputed climatology | **2001–2025** | Live API `header.range` and the `messages` member |
| Custom climatology period | accepted by the **point** endpoint (`start`/`end` years, both together) | Live API: a 2010–2020 request answered HTTP 200 with "computed for a custom climatological period" |
| Rate limiting | HTTP **429** is a defined response code; NASA warns that excessive synchronous requests may be blocked | NASA API overview |

There is **no published numeric quota**. The service is treated as rate-limited
shared infrastructure: one request at a time, cached aggressively, with
back-off on 429 and 5xx.

## 4. Response format (verified on 2026-12-15)

Point responses are GeoJSON-shaped but **hybrid**: the data series sits under
`properties.parameter`, while `header`, `parameters`, `messages` and `times`
are **siblings of `properties` at the top level**. There is no
`parameters_metadata` member — the unit metadata lives in `parameters`.

Trimmed daily response (T2M + PRECTOTCORR + ALLSKY_SFC_SW_DWN, 1–3 November
2026, 78°E / 20°N):

```json
{
  "type": "Feature",
  "geometry": { "type": "Point", "coordinates": [78.0, 20.0, 324.2] },
  "properties": {
    "parameter": {
      "T2M": { "20261101": 27.63, "20261102": 27.51, "20261103": 27.33 },
      "PRECTOTCORR": { "20261101": 0.0, "20261102": 0.0, "20261103": 0.0 },
      "ALLSKY_SFC_SW_DWN": { "20261101": 18.29, "20261102": 17.73, "20261103": 17.4 }
    }
  },
  "header": {
    "title": "NASA/POWER Source Native Resolution Daily Data",
    "api": { "version": "v2.10.5", "name": "POWER Daily API" },
    "sources": ["MERRA2", "FLASHFLUX"],
    "fill_value": -999.0,
    "time_standard": "LST",
    "start": "20261101",
    "end": "20261103"
  },
  "messages": [],
  "parameters": {
    "T2M": { "units": "C", "longname": "Temperature at 2 Meters" },
    "PRECTOTCORR": { "units": "mm/day", "longname": "Precipitation Corrected" },
    "ALLSKY_SFC_SW_DWN": {
      "units": "MJ/m^2/day",
      "longname": "All Sky Surface Shortwave Downward Irradiance"
    }
  },
  "times": { "data": 0.136, "process": 0.01 }
}
```

The `sources` array names the products that actually contributed to the
requested period: `MERRA2` for the reanalysis years and `FLASHFLUX` for the
near-real-time tail, so a recent request lists both.

The `coordinates` array is **longitude-first** and its third element is the
grid-cell elevation in metres — AgroSat reads it as `grid_elevation_m`
(ADR-0009).

Regional responses are a `FeatureCollection`: one `Feature` per grid cell,
each with its own `geometry` and `properties.parameter`, plus the same
top-level `header` / `parameters` / `messages` / `times` members.

**Time keys**

| Resolution | Key format | Meaning |
| --- | --- | --- |
| Daily | `YYYYMMDD` (e.g. `20240101`) | one day |
| Monthly | `YYYYMM` (e.g. `202401`) | one calendar month |
| Monthly / annual | `YYYY13` (e.g. `202413`) | the annual aggregate of that year |
| Climatology | `JAN` … `DEC` | monthly normal |
| Climatology | `ANN` | annual normal |

**Missing data.** Missing values are the numeric fill value `-999.0`, also
published as `header.fill_value`. The API documentation states plainly: "The
APIs display missing data as -999 values." The adapter converts every fill
value into an **explicit missing observation** with
`missing_data_reason = "provider_fill_value"` and a `fill_value` quality flag.
A fill value is **never** stored as `0` and never stored as a present value.

**Units.** The response `parameters` member carries the unit for every
parameter (`units`, `longname`). The unit reported in the live response is
always preferred over the catalogue.

## 5. Verified parameter catalogue (AG community)

The table below is the content of `workers/ingestion/providers/parameters.py`.
Only these parameters are supported; every entry was verified against the
official NASA POWER documentation **and** the live API on **2026-12-15**
(Manager catalogue plus live temporal responses). Any other parameter code is
rejected client-side before a request is sent.

| Code | Long name | Unit | Temporal resolutions | Aggregation | Native resolution | Source |
| --- | --- | --- | --- | --- | --- | --- |
| `T2M` | Temperature at 2 Meters | `C` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `T2M_MAX` | Temperature at 2 Meters Maximum | `C` | daily, monthly, climatology | max | 0.5° lat × 0.625° lon | MERRA2 |
| `T2M_MIN` | Temperature at 2 Meters Minimum | `C` | daily, monthly, climatology | min | 0.5° lat × 0.625° lon | MERRA2 |
| `PRECTOTCORR` | Precipitation Corrected | `mm/day` (hourly: `mm/hour`) | hourly, daily, monthly, climatology | total | 0.5° lat × 0.625° lon | MERRA2 |
| `RH2M` | Relative Humidity at 2 Meters | `%` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `WS2M` | Wind Speed at 2 Meters | `m/s` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `ALLSKY_SFC_SW_DWN` | All Sky Surface Shortwave Downward Irradiance | `MJ/m^2/day` (hourly: `MJ/hr`) | hourly, daily, monthly, climatology | total | 1° × 1° | CERES_SYN1deg |
| `T2MDEW` | Dew/Frost Point at 2 Meters | `C` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `QV2M` | Specific Humidity at 2 Meters | `g/kg` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `WS10M` | Wind Speed at 10 Meters | `m/s` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `PS` | Surface Pressure | `kPa` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `TS` | Earth Skin Temperature | `C` | hourly, daily, monthly, climatology | mean | 0.5° lat × 0.625° lon | MERRA2 |
| `EVPTRNS` | Evapotranspiration Energy Flux | `MJ/m^2/day` (hourly: `MJ/hr`) | hourly, daily, monthly, climatology | total | 0.5° lat × 0.625° lon | MERRA2 |
| `ALBEDO` | Surface Albedo | `1` (dimensionless) | **hourly only** | mean | 0.02° × 0.02° (North America only) | TEMPO |

Caveats:

- `T2M_MAX` and `T2M_MIN` are **not** available hourly. The live API rejects
  them with HTTP 422 ("One of your parameters is incorrect: T2M_MAX.").
- `ALBEDO` comes from TEMPO, is **hourly only**, and covers **North America
  only**. The daily, monthly and climatology endpoints reject it with HTTP
  422 ("One of your parameters is incorrect: ALBEDO.").
- Solar parameters (`ALLSKY_SFC_SW_DWN`) start in 1984 and use a 1° grid.
- The default daily parameter set (`DEFAULT_DAILY_PARAMETERS`) is `T2M`,
  `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, `RH2M`, `WS2M`, `ALLSKY_SFC_SW_DWN`.
- The 0.02° TEMPO grid and the North-America-only extent come from the
  repository catalogue and the Manager API definition ("Surface albedo from the
  TEMPO V04 Level 3 support data"); they were not separately confirmed against
  a POWER FAQ page.
- POWER's temporal services expose the **Regional** option for Climatology,
  Monthly and Daily, but **not** for Hourly (hourly is point-only).

## 6. Unit normalisation

Values are stored in AgroSat's canonical unit vocabulary
(`UNIT_NORMALISATION` in `workers/ingestion/providers/parameters.py`):

| POWER native unit | Canonical unit |
| --- | --- |
| `C` | `degC` |
| `%` | `percent` |
| `mm/day` | `mm/day` |
| `mm/hour` | `mm/hour` |
| `m/s` | `m/s` |
| `MJ/m^2/day` | `MJ/m2/day` |
| `MJ/hr` | `MJ/hr` |
| `g/kg` | `g/kg` |
| `kPa` | `kPa` |
| `1` | `dimensionless` |

The **native unit is always preserved**: it is written into the observation's
`quality_flags` under `native_unit`, into the dataset row's `units` map, and
into the observation provenance under `native_units`. Normalisation never
discards what the provider actually published.

## 7. Provenance, coverage and freshness

Every observation is stored with a JSONB `provenance` document. The POWER
adapter fills it with (`Provenance.as_dict()`):

| Field | Value |
| --- | --- |
| `provider` | `NASA_POWER` |
| `dataset_code` | `POWER_AG_DAILY_POINT` / `POWER_AG_MONTHLY_POINT` / `POWER_AG_CLIMATOLOGY_POINT` |
| `collection` | the API version string from `header.api.version` (e.g. `v2.10.5`) |
| `landing_page` | `https://power.larc.nasa.gov/` |
| `documentation_url` | `https://power.larc.nasa.gov/docs/services/api/` |
| `license_information` | `CC BY 4.0` |
| `attribution` | the POWER reference sentence (see §10) |
| `request_url` | the full request URL including the sorted query parameters |
| `retrieved_at` | UTC timestamp of the retrieval (the cache's storage time for a cache hit) |
| `source_timestamp` | **`null`** — POWER publishes no generation timestamp |
| `native_units` | parameter code → native unit reported by the API |
| `api_version`, `api_name`, `title`, `sources`, `time_standard`, `fill_value`, `community`, `temporal_resolution` | copied from the response `header` |
| `from_cache`, `request_attempts` | how the payload was obtained |
| `grid_elevation_m` | the third geometry coordinate, when present |
| `climatology_range` | the `range` member, for climatology responses |

Per-observation `quality_flags` add `source`, `time_standard`,
`native_unit`, `aggregation`, `spatial_resolution`, `long_name`,
`grid_elevation_m`, `period_label` (climatology) and `from_cache`.

**Coverage, freshness and quality rows** are dataset-specific and are written
by `IngestionService.store_result()` after a successful fetch:

- `temporal_coverage` — the requested start/end, `actual_count` (rows
  written) and `status` (`complete` when nothing was missing, `gappy`
  otherwise). The status vocabulary is `complete | gappy | delayed |
  not_applicable`.
- `spatial_coverage` — the field boundary geometry, `status = "available"` and
  the validity window.
- `data_freshness` — per variable: `latest_observed_at` (the newest present
  value; explicit missing observations do not advance it), `latest_ingested_at`
  and `status = "fresh"` (vocabulary `fresh | stale | unknown`).
- `quality_information` — the number of missing values, recorded as the
  `missing_data` quality flag with the reason `provider_fill_value`.

These rows are **never** inferred from another dataset: each dataset keeps its
own spatial, temporal, freshness and quality metadata (ADR-0011).

## 8. Reliability behaviour

The shared base class (`workers/ingestion/providers/base.py`) implements the
HTTP concerns for every adapter:

- **Response cache** (`cache.py`) — a filesystem cache under
  `AGROSAT_POWER_CACHE_DIR` (default `var/cache/power`). The key is the
  SHA-256 of the URL plus the sorted query parameters; entries expire after
  `AGROSAT_POWER_CACHE_TTL_SECONDS` (default 3600). A cached payload is
  returned with `from_cache: true` and the *cache* timestamp as
  `retrieved_at`, so it never masquerades as a fresh response.
- **Client-side rate limiting** (`rate_limit.py`) — a minimum interval
  between calls, derived from `AGROSAT_POWER_RATE_LIMIT_PER_SECOND`
  (default `0.5`, i.e. one request every two seconds).
- **Retries with exponential backoff** — `AGROSAT_POWER_MAX_RETRIES`
  (default 3) attempts; the delay is `base × 2^(attempt-1)` with jitter, and a
  `Retry-After` header is honoured when the service sends one.
- **Error classification** (`errors.py`) — three dispositions:
  - `TRANSIENT` — timeouts, connection errors, HTTP 429 and HTTP 5xx; retried
    with back-off.
  - `PERMANENT` — any other HTTP 4xx (for example the HTTP 422 for an
    unsupported parameter) and an unparsable payload; **not** retried, because
    repeating the request cannot change the answer.
  - `AUTHENTICATION` — a configuration problem; not retried automatically.
- **Missing dates** — a date absent from the response produces no row, and a
  fill value produces an explicit missing observation. Neither is silently
  turned into a zero.

At the queue level the Huey task `ingest_power_daily` is registered with
`retries=3`, `retry_delay=10`, `retry_backoff=2` and `timeout=900`.

## 9. How to run it

**Request ingestion over HTTP.** The endpoint requires a bearer token
(`Authorization: Bearer <access_token>`) and accepts a field id, a date range
and an optional parameter list:

```http
POST /api/v1/ingestion/power
Content-Type: application/json
Authorization: Bearer <access_token>

{
  "field_id": "0f4d2c1e-....",
  "start_date": "2024-01-01",
  "end_date": "2024-01-31",
  "parameters": ["T2M", "PRECTOTCORR", "ALLSKY_SFC_SW_DWN"]
}
```

The call returns **HTTP 202** with the job record; the worker then fetches
the data and stores it. `GET /api/v1/ingestion/jobs/{job_id}` returns the job
together with its attempts.

The service validates the request before the job is created: the field must
belong to the authenticated user, `end_date` must not precede `start_date`,
the range must not exceed **366 days** inclusive, the parameters must exist in the
catalogue and be available at daily resolution, and the idempotency key
(`NASA_POWER:daily:<field>:<start>:<end>:<sorted codes>`) must be new.

**Run the worker** (from the repository root, with the virtual environment
active):

```powershell
python -m ingestion.main
```

`--check` verifies the queue connection and exits; `--once` starts the worker,
processes the queued jobs and stops.

**Live test against the real service** (opt-in, skipped by default):

```powershell
$env:AGROSAT_RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest workers\ingestion\tests\test_power_live.py -v
```

Without the environment variable the live test is skipped with the reason
"set AGROSAT_RUN_LIVE_TESTS=1 to run live provider tests".

## 10. Licence and attribution

- The licence recorded in the repository catalogue is **CC BY 4.0**
  (`PowerProvider.LICENSE_INFORMATION`), stored on the dataset row and in every
  observation's provenance. The NASA pages cited below require attribution but
  do not spell out that licence string themselves, so the value is documented
  here as the project's catalogue entry rather than as a quotation from the
  cited page.
- NASA asks that users cite the POWER project, including the **service name**,
  the **version number** and the **date accessed**. AgroSat records the
  service name (`NASA POWER`), the API version (`header.api.version`, e.g.
  `v2.10.5`) and the retrieval date (`retrieved_at`) in the provenance of every
  observation.
- The required reference sentence, reproduced verbatim in the attribution field
  of every observation, is:

  > The data was obtained from National Aeronautics and Space Administration
  > (NASA) Langley Research Center's Prediction Of Worldwide Energy Resources
  > (POWER) project funded through the NASA Earth Science Division.

- NASA also asks that a reference, web link or reprint of any published work
  that uses POWER data is sent to the project, and that users notify the
  project when POWER data is transmitted to other researchers.

Sources: [referencing guide](https://power.larc.nasa.gov/docs/referencing/) ·
[API services overview](https://power.larc.nasa.gov/docs/services/api/).

## 11. Known limitations and what is not implemented

- **Regional ingestion is implemented in the adapter but not exposed by the
  API.** `fetch_daily_regional()` exists and the regional routes answer
  correctly, but the HTTP surface only exposes the daily *point* ingestion
  (`POST /api/v1/ingestion/power`). The monthly-regional and
  climatology-regional paths are declared as constants; they have no dedicated
  fetch method yet.
- **No hourly ingestion.** The hourly endpoint and the hourly parameters are
  documented above and verified live, but the ingestion path is daily only.
- **No rasters from POWER.** POWER point observations are never converted into
  a COG or any other raster file. A point value has no raster representation,
  and manufacturing one would fabricate spatial detail the product does not
  contain (ADR-0008, `docs/DATA_SOURCES.md`).
- **Coverage is coarse.** Grid cells are roughly 50 km across, so POWER is
  regional context and a trend baseline — never the sole basis for a plot-level
  warning. NASA also warns that an application which keeps requesting the same
  relative location "will potentially be blocked".
- **No generation timestamp.** POWER publishes no per-response production time,
  so `source_timestamp` is stored as `null` and the freshness of a value must
  be judged from `retrieved_at` and the coverage rows.
- **Records have different lengths.** Solar parameters start in 1984 while
  meteorology starts in 1981, so a request spanning 1981–1984 returns missing
  values for the solar parameter.
- **Near-real-time is not real time.** GEOS-IT is generally ready within about
  two days, and MERRA-2 is typically updated every several months. The daily
  endpoint reaches "Near Real Time", not instantaneous values.
- **Latency varies.** NASA reports a latency of **2–3 days** for the
  meteorological parameters and **5–7 days** for the solar parameters
  ([FAQ: data](https://power.larc.nasa.gov/docs/faqs/data/)).
- **Missing data is numeric.** A consumer that reads the raw API must still
  handle `-999.0`; the API itself never signals absence by omitting a time
  key.
- **The elevation in the response is the grid-cell average**, not the local
  site elevation — NASA calls this out explicitly in the FAQ, and it matters
  in mountainous terrain.
