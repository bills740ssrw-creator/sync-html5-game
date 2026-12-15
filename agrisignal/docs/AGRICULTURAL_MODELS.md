# Agricultural Models

Scientific direction for AgriSignal's modelling milestones. **Milestone 2
still contains no models** — it delivers the data foundation (including NASA
POWER observations) that the models will consume. This document defines what
may be implemented, from where, and how it gets validated.

## 0. What Milestone 2 does and does not provide

- A crop cycle stores only what the user declared: crop identity, variety,
  sowing and expected harvest dates and an operational status. **No base
  temperature, no stage length, no yield parameter** is stored, because none
  of them is verified with a citation yet (AGENTS.md §3).
- NASA POWER observations are **inputs**, not model outputs. They are
  reanalysis/modelled estimates of a ~50 km grid cell: they must never be
  presented as measurements at the field, and never as a forecast.
- POWER units are normalised once, in the provider layer (canonical units
  such as `degC`, `mm/day`, `MJ/m2/day`), and the provider's native unit is
  preserved beside every value.
- A value that POWER could not supply (fill value `-999.0`) is stored as an
  explicit missing observation with a `missing_data_reason`. Models must skip
  such values and report the gap — they must never substitute zero.
- Every POWER observation carries provenance, so a model output can state
  which observations produced it and how old they are.

## 1. Governing integrity rules

1. **No fabricated science.** Every parameter (base temperature, crop
   coefficient, threshold) enters the code with a citation: publication,
   edition/page or authoritative dataset, and retrieval date. Uncited
   parameters stay `NULL` and dependent code must raise or degrade loudly.
2. **Published equations, implemented exactly.** FAO-56 and GDD formulas are
   transcribed from the cited publication and pinned by regression tests
   against the publication's own worked examples.
3. **No LLM in the scientific path.** `crop_models` and `risk_engine` never
   call language models. LLMs may only assist *wording* of advisories later,
   behind the provider abstraction, and can never emit measurements.
4. **Outputs are labelled.** Every model result persists its model version,
   inputs and parameter sources so any advisory can explain its derivation.

## 2. Planned crop phenology models (M3)

- **Growing Degree Days (GDD / thermal time)**:
  `GDD = max(0, (T_mean − T_base))` accumulated daily; optionally capped
  upper methods (single/double sine) for regions where `T_min > T_base`
  handling matters. `T_base` per crop comes from the source-cited catalogue.
- **Stage estimation** (emergence, vegetative, flowering, maturity) as
  GDD-threshold intervals per crop per variety class — populated only from
  cited agronomy sources (FAO publications, peer-reviewed varieties, public
  extension services).
- **Uncertainty**: stage boundaries are ranges, not points; advisories express
  them as such.

## 3. FAO-56 water balance (M3)

- **Reference evapotranspiration ET₀** via the FAO-56 Penman–Monteith
  (FAO Irrigation and Drainage Paper 56, Eq. 6, Ch. 4) requiring temperature,
  humidity, wind and radiation (ERA5-Land + IMERG inputs).
- **Dual crop coefficient**: `Kc = Kcb + Ke` (FAO-56 Ch. 7), separating
  transpiration from evaporation; Kcb curves per stage from the cited
  catalogue, Ke from a daily soil-water balance of the evaporation layer.
- **Root-zone water balance** (FAO-56 Ch. 8): daily debit/credit accounting
  with TAW/RAW, expressed for the parcel's soil properties.
- **Validation pinning**: the FAO-56 publication's worked examples (e.g. the
  ET₀ calculation examples in Table 4-2ff and dual-Kc example in Ch. 7)
  become golden tests; CI fails if implementation drifts.

## 4. Vegetation indices (M3)

Computed from surface-reflectance products (Sentinel-2 L2A, Landsat 8/9,
MODIS/VIIRS) with provider cloud masks applied; formulas are the published
standard ones, e.g.:

- **NDVI** = (NIR − Red) / (NIR + Red) — Rouse et al., 1974.
- **EVI** = G · (NIR − Red) / (NIR + C1·Red − C2·Blue + L) — Huete et al.,
  2002 (MODIS collection coefficients; per-sensor coefficients only from
  citations).
- **NDWI** = (Green − NIR) / (Green + NIR) — McFeeters, 1996.

Rules: indices always carry the input scene's provenance; compositing states
its window; masked pixels are excluded and counted (coverage % persisted).

## 5. Risk detection (M4)

- **Transparent threshold rules first**: heatwave, frost, drought (rainfall
  deficit + soil moisture), heavy rainfall, fire-weather (wind × humidity ×
  temperature; FWI-class index later). Each rule documents threshold source
  and validity domain; no opaque scoring.
- **Forecast-aware**: rules combine observed and forecast inputs, always
  labelled with which is which.
- **No black boxes.** Any statistical/ML layer arrives only after threshold
  rules are validated, and must remain explainable per advisory.

## 6. Scientific validation requirements (binding)

1. **Golden datasets**: published worked examples pinned as regression tests
   (FAO-56 examples, standard index calculations on synthetic scenes with
   hand-computed values).
2. **Unit tests at every conversion**: units, timezone (UTC-only internally),
   coordinate (EPSG:4326) and aggregation windows are individually tested.
3. **Range/physical checks**: outputs carry plausibility bounds (e.g. ET₀ ≥ 0,
   Kc within cited stage ranges) — violations fail loudly, never silently clamp.
4. **Provenance completeness**: any model output missing input provenance is a
   test failure, not a warning.
5. **Field validation (later)**: before public launch, advisories are compared
   against agronomist-reviewed cases per region; discrepancies are tracked as
   issues, not tuned away silently.
6. **Review**: model milestone completion requires a written validation note
   in `docs/` summarising test evidence.
