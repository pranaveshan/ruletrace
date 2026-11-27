# RuleTrace

Rule-change intelligence for Indian scholarship and education-benefit notifications. The
application ingests approved official documents, preserves evidence-linked versions, extracts
candidate rules for human review, compares versions, and explains possible effects on a
described applicant profile. It never issues an eligibility verdict.

## Release status

**Prepared for a reproducible release; not deployed or verified on a production host.**

This repository now contains the production-shaped topology, images, environment templates,
migration and worker services, health checks, structured logs, CI, and the backup/recovery
runbook. No live URL is claimed. No production deployment, image build, TLS certificate,
backup restore or real-world extraction benchmark has been verified on the preparation
machine. Docker was unavailable there, so the Compose stack was not started. Treat the
checklist in [docs/deployment.md](docs/deployment.md#8-release-checklist) as mandatory.

## Architecture

A modular monolith with one PostgreSQL database and one backend image used by four roles:

```
TLS reverse proxy (deployment-specific)
              │
        frontend nginx :8080 ──────── static React SPA
              │  /api, /healthz, /readyz
              ▼
        FastAPI API :8000 ─────────── PostgreSQL (system of record)
              │                         Redis (broker/cache)
              └── Celery worker + beat ─ documents volume
```

- **API:** FastAPI, typed settings, SQLAlchemy, PostgreSQL, Redis-backed Celery.
- **Workers:** the same image runs Celery ingestion, rule extraction and a diagnostic task.
  Beat has no schedule by default; no source is fetched automatically.
- **Frontend:** React/TypeScript/Vite built once and served by nginx, which proxies the API on
  the same origin.
- **Persistence:** PostgreSQL named volume, Redis AOF named volume, document bytes in a
  separate named volume. Evidence and provenance remain in PostgreSQL.
- **Migrations:** Alembic runs as a one-shot `migrate` service before the API and workers.
- **Observability:** `/healthz`, `/readyz`, nginx health, Compose health checks, JSON access
  and application logs with request correlation.

Detailed documents:

| Document | Contents |
|---|---|
| [production-architecture.md](docs/production-architecture.md) | implemented runtime topology, trust boundaries, data flows, failure modes |
| [deployment.md](docs/deployment.md) | exact production instructions, verification gates, release checklist |
| [setup.md](docs/setup.md) | local setup, tests and credential-free demo |
| [operations.md](docs/operations.md) | health, logs, backup, restore and recovery |
| [architecture.md](docs/architecture.md) | design baseline and product constraints |
| [api-specification.md](docs/api-specification.md) | API boundary and publication gates |
| [database-design.md](docs/database-design.md) | entities and constraints |
| [threat-model.md](docs/threat-model.md) | security and privacy threat model |

## Production quick start

These steps are a summary. The authoritative procedure, verification and rollback steps are
in [docs/deployment.md](docs/deployment.md).

```bash
git clone <repository-url> ruletrace
cd ruletrace
cp .env.production.example .env
chmod 600 .env
```

Generate and set two independent secrets in `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # ADMIN_API_TOKEN
python -c "import secrets; print(secrets.token_urlsafe(48))"   # POSTGRES_PASSWORD
```

Set `CORS_ORIGINS` to the real HTTPS origin, leave `APP_ENV=production`, `DEBUG=false`,
`ENABLE_API_DOCS=false`, and keep `LOG_FORMAT=json`.

```bash
export RULETRACE_IMAGE_TAG="$(date -u +%Y%m%dT%H%M%SZ)"
docker compose build --pull
docker compose up -d
docker compose ps
docker compose logs --tail=100 migrate api worker
```

Compose waits for PostgreSQL and Redis, runs `alembic upgrade head` in `migrate`, then starts
the API, worker, beat and frontend. The API and frontend bind to loopback only. Put a TLS
reverse proxy in front of `127.0.0.1:8080`; see [docs/deployment.md](docs/deployment.md#4-put-tls-in-front).

Verify at minimum:

```bash
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS http://127.0.0.1:8080/nginx-health
curl -fsS http://127.0.0.1:8080/ | grep -q '<div id="root">'
test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/docs)" = "404"
docker compose run --rm migrate alembic current
docker compose exec worker celery -A app.workers.celery_app.celery_app inspect ping --timeout 5
```

A health response is not a deployment verification. Complete the authenticated browser
journey through the public TLS hostname in [docs/deployment.md](docs/deployment.md#7-verification).

## Local development

Prerequisites: Python 3.11+, Node.js 20+, npm 10+, Git. PostgreSQL and Redis are only needed
for the full stack; the test suite does not require them.

```bash
cp .env.example .env
```

Generate a local `ADMIN_API_TOKEN` and `POSTGRES_PASSWORD`; there are no usable defaults in
the repository. Then:

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows Git Bash
# source .venv/bin/activate          # Linux/macOS
python -m pip install -e "./backend[dev]"

cd backend
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Local API documentation is available at
`http://127.0.0.1:8000/docs` only while `ENABLE_API_DOCS=true` in a non-production
environment.

### Fictional local demo

The SQLite demo contains clearly labelled fictional data and is not a production seed. It
requires operator-supplied values and prints no credential:

```bash
cd backend
export RULETRACE_DEMO_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(18))')"
export RULETRACE_DEMO_ADMIN_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m scripts.dev_server
```

See [docs/setup.md](docs/setup.md) for the complete local workflow and troubleshooting.

## Configuration and secrets

- All runtime configuration is environment-driven; see [.env.example](.env.example) and
  [.env.production.example](.env.production.example).
- `.env` is git-ignored. There is no checked-in password, bearer token, API key or seed
  credential.
- Production startup rejects: empty, short or template database passwords, `DEBUG=true`,
  `ENABLE_API_DOCS=true`, wildcard CORS, an absent/short/template admin token, and a relative
  or publicly served document path.
- `/docs` and `/openapi.json` are disabled by default and cannot be enabled in production.
- Store production secrets in the host secret manager or a permission-restricted `.env`
  owned by the deployment account. Never put them in an image, the frontend build, CI logs,
  screenshots or this repository.
- Rotate `ADMIN_API_TOKEN` and the database password after suspected exposure; restart the
  API/worker services and revoke sessions.

The frontend's default production build uses same-origin API paths. `VITE_API_BASE_URL` is a
build-time override for a separately hosted API; it is not a secret.

## Workers and migrations

The `worker` service consumes the Celery queues. The registered tasks are
`ruletrace.ingestion.ingest_document`, `ruletrace.rules.extract` and
`ruletrace.health.ping`. The API currently performs ingestion and extraction synchronously;
the tasks use the same service layer. Beat is present but has **no schedule** by default, so
no source is polled or published automatically.

```bash
docker compose logs -f worker
docker compose exec worker celery -A app.workers.celery_app.celery_app inspect ping --timeout 5
```

Migrations run automatically through the one-shot `migrate` service. To apply them manually
after a new revision:

```bash
docker compose run --rm migrate alembic upgrade head
docker compose run --rm migrate alembic current
```

Migrations are forward-only in shared environments. Review generated revisions, take a backup
before applying, and use [operations.md](docs/operations.md) for recovery.

## Health, logs and backups

- `GET /healthz` — API process liveness, no dependency access.
- `GET /readyz` — PostgreSQL and Redis reachability; `503` when either fails.
- `GET /nginx-health` — frontend process liveness.
- Container health checks are declared in `docker-compose.yml` and the Dockerfiles.
- Set `LOG_FORMAT=json`; API and workers emit structured lines with request IDs and HTTP
  metadata. Docker log rotation is configured; ship logs to an external destination for
  production retention.
- PostgreSQL and the document volume must be backed up together. Commands, restore tests,
  RPO/RTO guidance and recovery scenarios are in [docs/operations.md](docs/operations.md).

No automated backup scheduler, off-host storage, encryption key management or restore
verification is included. Those are deployment responsibilities.

## Tests and CI

Local backend:

```bash
cd backend
pytest -q
ruff check .
ruff format --check .
```

Local frontend:

```bash
cd frontend
npm ci
npm run typecheck
npm run lint
npm run build
```

GitHub Actions [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every pull
request and on pushes to `main`:

1. backend format, lint and pytest;
2. frontend install, typecheck, lint and production build;
3. PostgreSQL 16 service with `alembic upgrade head` and a schema assertion.

The CI workflow does **not** deploy and does not require production secrets. Docker image
building is not currently a CI job; build and scan images before a release.

## Release checklist

The full version is in [docs/deployment.md](docs/deployment.md#8-release-checklist). At minimum:

- [ ] CI green for the exact release revision.
- [ ] Backend tests/lint/format and frontend typecheck/lint/build pass.
- [ ] PostgreSQL migrations apply cleanly to a fresh database.
- [ ] `.env` is untracked, `chmod 600`, and has no `REPLACE_ME` values.
- [ ] Unique admin token and database password stored in the secret manager.
- [ ] `/docs` and `/openapi.json` return 404 in production.
- [ ] All Compose services healthy; worker `inspect ping` succeeds.
- [ ] `/healthz`, `/readyz`, `/nginx-health` and the SPA work through TLS.
- [ ] Authenticated account, scheme, evidence and sign-out journey tested through the public hostname.
- [ ] Structured logs verified without secrets or applicant data.
- [ ] Backup taken and a restore tested separately.
- [ ] Rollback image digests and procedure recorded.

## Known limitations

- **Not deployed or production-verified.** No live URL, hosting result or uptime claim is made.
- **Docker unavailable during preparation.** Images and Compose were not built here; Docker
  build, health checks and migration startup must be verified on the target host.
- **TLS/reverse proxy is not included.** A TLS terminator is required in front of the frontend.
- **No real-world extraction benchmark.** Rule extraction correctness is assisted by a
  deterministic extractor and human review; real-document precision/recall is not established.
- **No automated backup service.** Backup scheduling, encryption, off-host storage and restore
  tests remain operator responsibilities.
- **Rate limiting is in-process and per-IP.** Use a distributed edge limiter and account-aware
  login protection for an internet-facing deployment.
- **Frontend tokens live in browser storage.** No XSS sink is known, but an HttpOnly-cookie or
  backend-for-frontend session design is preferable for a high-assurance release.
- **No eligibility claims.** Impact output is explanatory only and must not be presented as an
  eligibility, approval or selection decision.
