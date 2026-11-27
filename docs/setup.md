# Local setup and development

This guide is for contributors running RuleTrace on a workstation. For a production host, use
[deployment.md](deployment.md).

## 1. Prerequisites

- Python 3.11–3.14 for the backend (CI uses 3.12; the local suite was last verified on 3.14).
- Node.js 20+ and npm 10+ for the frontend.
- Git.
- Docker Desktop/Engine with Compose v2 is optional but is the easiest way to run PostgreSQL
  and Redis. The backend test suite does not need either service.
- On Windows, use PowerShell or Git Bash; the commands below use bash syntax.

## 2. Environment

```bash
cp .env.example .env
chmod 600 .env
```

Generate a local administrator token and a local PostgreSQL password:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put those values in `.env`:

```dotenv
APP_ENV=development
ENABLE_API_DOCS=true
ADMIN_API_TOKEN=<generated value>
POSTGRES_PASSWORD=<generated value>
```

There are no usable credential defaults in the repository. Compose refuses to start when
`POSTGRES_PASSWORD` is empty. `.env` is git-ignored.

## 3. Backend without Docker

Install the package and its development tools:

```bash
python -m venv .venv
source .venv/Scripts/activate      # Windows Git Bash
# source .venv/bin/activate        # Linux/macOS
python -m pip install --upgrade pip
python -m pip install -e "./backend[dev]"
```

With PostgreSQL and Redis available (for example `docker compose up -d db redis`), run:

```bash
cd backend
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API reads `.env` from the current directory or its parent. Local docs are at
`http://127.0.0.1:8000/docs` only when `ENABLE_API_DOCS=true`; production rejects that setting.

### SQLite demo (no PostgreSQL)

The demo is a fictional, local-only interface fixture. It is not production data and must
never be used for a release deployment. Supply your own demo credentials; the seed has no
default password:

```bash
cd backend
export RULETRACE_DEMO_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(18))')"
export RULETRACE_DEMO_ADMIN_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m scripts.dev_server
```

The server uses `backend/var/ruletrace-dev.db`, which is git-ignored. It refuses to seed when
`RULETRACE_DEMO_PASSWORD` is missing or shorter than 12 characters. No password or token is
printed in source or logs. The fixture data is marked `is_fictional=true` and must not be
presented as a real government rule.

## 4. Frontend

```bash
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api`, `/healthz`, `/readyz`, `/docs` and
`/openapi.json` to `http://127.0.0.1:8000`. Override the proxy target with
`VITE_PROXY_TARGET` if the API is elsewhere.

Production build:

```bash
npm run typecheck
npm run lint
npm run build
```

The static output is `frontend/dist`. The production frontend image serves that output through
nginx and proxies API traffic on the same origin.

## 5. Workers

With PostgreSQL and Redis running, start a worker and beat in separate terminals:

```bash
cd backend
celery -A app.workers.celery_app.celery_app worker --loglevel=INFO --pool=solo   # Windows
celery -A app.workers.celery_app.celery_app worker --loglevel=INFO               # Linux
celery -A app.workers.celery_app.celery_app beat --loglevel=INFO
```

The Windows `--pool=solo` requirement is a Celery limitation, not an application setting. The
only tasks currently registered are `ruletrace.ingestion.ingest_document`,
`ruletrace.rules.extract` and the diagnostic `ruletrace.health.ping`. Beat has no schedule by
default; nothing is fetched or published automatically. Do not add a fake schedule to make
the worker look busy.

## 6. Tests and checks

Backend:

```bash
cd backend
pytest -q
ruff check .
ruff format --check .
```

The default suite uses in-memory SQLite fixtures and does not require PostgreSQL or Redis.
PostgreSQL constraints and migrations are checked separately in CI and with Alembic.

Frontend:

```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

Formatting:

```bash
cd backend && ruff format .
cd ../frontend && npm run format
```

## 7. Migrations

```bash
cd backend
alembic current
alembic upgrade head
```

Create a revision after changing models:

```bash
alembic revision --autogenerate -m "describe the change"
```

Review every generated migration. Migrations are forward-only in shared environments; take a
backup before applying one and use the recovery runbook rather than an untested `downgrade`.

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Set POSTGRES_PASSWORD in .env` | `.env` is missing or the password is empty. Generate a value, do not use a checked-in placeholder. |
| `readyz` returns 503, database unavailable | PostgreSQL is not running or credentials/host are wrong. Check `docker compose ps db` and logs. |
| `readyz` returns 503, Redis unavailable | Redis is not running; check `REDIS_URL`. |
| `python -m scripts.dev_server` exits with a message about `RULETRACE_DEMO_PASSWORD` | Set that environment variable to at least 12 characters. |
| Celery exits immediately on Windows | Use `--pool=solo` or run the worker through Compose. |
| Frontend cannot reach the API | Check the API is on `127.0.0.1:8000` and `VITE_PROXY_TARGET` is correct. |

Do not put real credentials or applicant data in a local demo database, screenshots, issues or
test fixtures.
