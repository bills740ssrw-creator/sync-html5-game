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

## `ingestion` (Milestone 2)

The ingestion worker is implemented. It owns the provider adapters and runs the
Huey task `ingest_power_daily` (NASA POWER, daily point observations).

| Path | Purpose |
| --- | --- |
| `workers/ingestion/main.py` | Long-running entry point (`python -m ingestion.main`) |
| `workers/ingestion/tasks.py` | Huey task registration, retry policy, job lifecycle |
| `workers/ingestion/providers/base.py` | The reusable provider contract |
| `workers/ingestion/providers/power.py` | The NASA POWER adapter |
| `workers/ingestion/providers/parameters.py` | Verified parameter catalogue and unit metadata |

Windows (PowerShell), from the repository root:

```powershell
.\.venv\Scripts\python.exe -m ingestion.main --check   # verify the queue connection
.\.venv\Scripts\python.exe -m ingestion.main --once    # drain the queue and exit
.\.venv\Scripts\python.exe -m ingestion.main            # run continuously
```

The queue lives in the same PostgreSQL instance as the application — there is
no separate broker to start, and no Redis or Celery.

## Rules

- Workers communicate **only through the database** — no direct imports of
  another worker's internals, no private HTTP side channels.
- Scientific calculations (`crop_models`, `risk_engine`) must never depend on
  an LLM (see AGENTS.md).
- Every stored value derived from an external source carries
  `shared_types.ObservationMetadata` provenance.
- Each worker exposes a long-running entry point. The placeholders for the
  workers that are not implemented yet still raise `NotImplementedError` when
  invoked — deliberately, so a missing implementation is loud rather than
  silent.
