# RuleTrace backend

FastAPI service, SQLAlchemy 2.x models, Alembic migrations, and Celery workers. The API uses
PostgreSQL as the system of record and Redis as the Celery broker/readiness dependency.
Deployment instructions are in [`../docs/deployment.md`](../docs/deployment.md); local setup
is in [`../docs/setup.md`](../docs/setup.md).

## Layout

```
app/
  core/          settings, structured logging, database engine, Redis client, middleware
  api/           health/readiness/root and the versioned v1 router
  modules/       auth, sources, ingestion, rules, comparison, impact, catalog,
                 notifications and admin services/routers
  models/        SQLAlchemy declarative models
  workers/       Celery application, ingestion/extraction/health tasks
alembic/         migration environment and versions
tests/           Pytest suite (no external services required)
```

## Runtime roles

The same image runs:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --workers 2
celery -A app.workers.celery_app.celery_app worker --loglevel=INFO
celery -A app.workers.celery_app.celery_app beat --loglevel=INFO
alembic upgrade head
```

The API performs ingestion and rule extraction synchronously so the caller receives the
stored result or the exact failure. Celery tasks call the same service layer for scheduled or
backfill use. Beat has no schedule by default: no source is fetched or published automatically.

## Configuration

All configuration is environment-driven. There are no credential defaults. Production
startup rejects debug mode, API documentation, wildcard CORS, empty or short database/admin
credentials, template placeholders and relative/public document storage. See
[`../.env.production.example`](../.env.production.example).

Health and readiness:

- `GET /healthz` — process liveness, no dependency calls.
- `GET /readyz` — PostgreSQL and Redis; returns `503` if either fails.
- `GET /docs` and `GET /openapi.json` — disabled by default; production rejects enabling them.

## Tests

```bash
python -m pip install -e ".[dev]"
pytest -q
ruff check .
ruff format --check .
```

The default suite uses in-memory SQLite fixtures. PostgreSQL migrations are exercised in CI.
