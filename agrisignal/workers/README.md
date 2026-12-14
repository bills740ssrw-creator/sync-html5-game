# Workers

Background processing modules for the AgriSignal modular monolith. Workers run
in the same code base, virtual environment and image as the API — they are
separate *processes*, not separate services (no unnecessary microservices).

## Modules

| Worker         | Responsibility (implemented in later milestones)                                    |
| -------------- | ------------------------------------------------------------------------------------ |
| `ingestion`    | Provider registry, scheduling and orchestration for all external data pulls          |
| `satellite`    | Satellite product retrieval (Sentinel-2, Landsat, MODIS/VIIRS) and scene preparation |
| `weather`      | Meteorological retrieval (ERA5-Land, GPM IMERG, station feeds)                       |
| `crop_models`  | Phenology (GDD), FAO-56 water balance, vegetation index computation                  |
| `risk_engine`  | Threshold/forecast rule evaluation producing warnings                                |
| `advisory`     | Turning model and risk outputs into multilingual farmer advisories                   |

## Rules

- Workers communicate **only through the database** — no direct imports of
  another worker's internals, no private HTTP side channels.
- Scientific calculations (`crop_models`, `risk_engine`) must never depend on
  an LLM (see AGENTS.md).
- Every stored value derived from an external source carries
  `shared_types.ObservationMetadata` provenance.
- Each worker exposes a long-running entry point launched as
  `python -m workers.<name>.main`. Milestone 1 placeholders raise
  `NotImplementedError` when invoked — deliberately, so a missing
  implementation is loud rather than silent.
