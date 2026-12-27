# Integration tests

Tests that exercise real infrastructure: PostgreSQL + PostGIS (and, later,
migrations, worker pipelines and provider adapters against sandboxed APIs).

They are marked with the `integration` marker and **skip automatically** when
no database is configured, so `pytest` stays green on a fresh clone.

Run them against a real database (Docker or local PostgreSQL):

```bash
cp ../.env.example ../.env            # from this directory's parent
docker compose -f ../docker-compose.yml up -d db
alembic upgrade head                  # from apps/api, with the venv active
pytest -m integration                 # from the repository root
```
