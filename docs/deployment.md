# Production deployment

This is the supported single-host, Docker Compose deployment procedure. It prepares a
**production-shaped** stack: PostgreSQL, Redis, Alembic migrations, the FastAPI API, Celery
worker and beat, and a static React frontend served by nginx.

> **Verification status:** this repository has no recorded successful production deployment.
> The backend tests and frontend build pass locally, but Docker was unavailable on the
> preparation machine, so the images and Compose stack were not built or started there.
> Do not treat this document, the presence of a health check, or a successful image build as
> proof that a deployment works. Complete every gate in [Verification](#7-verification) on the
> target host.

## 1. Prerequisites

| Requirement | Minimum |
|---|---|
| Docker Engine with Compose v2 | A currently supported Engine release |
| Host | Linux x86_64 or arm64, 2 vCPU, 4 GB RAM, 20 GB free disk |
| Network | Outbound HTTPS from the worker for approved official sources; inbound 80/443 only at the TLS proxy |
| DNS and TLS | A hostname you control, terminated at a reverse proxy in front of this stack |
| Secrets | Generated with a cryptographic random source; stored outside source control |
| Backup target | Encrypted, off-host storage for PostgreSQL and the document volume |

The Compose file binds PostgreSQL, Redis, the API and the frontend to `127.0.0.1`. The only
public listener should be your TLS reverse proxy. Do not publish ports `5432`, `6379`, `8000`
or `8080` directly to the internet.

## 2. Obtain and configure the release

```bash
git clone <repository-url> ruletrace
cd ruletrace
cp .env.production.example .env
chmod 600 .env
```

Generate two independent secrets and put them in `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # ADMIN_API_TOKEN
python -c "import secrets; print(secrets.token_urlsafe(48))"   # POSTGRES_PASSWORD
```

Required edits in `.env`:

- `ADMIN_API_TOKEN` — at least 32 characters, unique to this deployment.
- `POSTGRES_PASSWORD` — unique, URL-safe or percent-encoded if used in `DATABASE_URL`.
- `POSTGRES_USER`, `POSTGRES_DB` — choose non-default values if your policy requires it.
- `CORS_ORIGINS` — the exact HTTPS origin of the deployed frontend. The bundled nginx proxy
  is same-origin, but this value must still be an explicit origin if a browser calls the API
  directly.
- `APP_ENV=production`, `DEBUG=false`, `ENABLE_API_DOCS=false`, `LOG_FORMAT=json`.
- `FORWARDED_ALLOW_IPS` — keep `*` only while the API port is loopback-only and reachable
  solely through the bundled nginx proxy. Otherwise set the proxy's exact address.

`ENABLE_API_DOCS=true` is rejected at startup in production. Swagger UI and the OpenAPI schema
are development surfaces; they are not exposed by a production process.

Check that the file is not tracked and contains no template placeholders:

```bash
git check-ignore -v .env
grep -n "REPLACE_ME" .env && echo "replace placeholders before starting" || true
```

## 3. Build and start

Use an immutable release tag so the running images can be identified later:

```bash
export RULETRACE_IMAGE_TAG="$(date -u +%Y%m%dT%H%M%SZ)"
docker compose build --pull
docker compose up -d
```

Compose starts `db` and `redis`, waits for their health checks, runs `migrate`
(`alembic upgrade head`) once, and only then starts `api`, `worker`, `beat` and `frontend`.
The command is idempotent; re-running it recreates changed containers but does not drop
volumes.

Inspect the rollout:

```bash
docker compose ps
docker compose logs --tail=100 migrate
docker compose logs --tail=100 api
docker compose logs --tail=100 worker
```

The `migrate` container must exit `0`. A failed migration stops the dependent API and worker.
Do not start the API manually to work around a migration failure; use the recovery procedure
in [operations.md](operations.md).

## 4. Put TLS in front

The bundled frontend listens on `127.0.0.1:8080` over HTTP for local proxying. Terminate TLS
at a reverse proxy on the same host, for example Caddy with a placeholder domain:

```caddyfile
ruletrace.example {
    reverse_proxy 127.0.0.1:8080
    encode gzip
}
```

Replace `ruletrace.example` with the real hostname; it is a placeholder, not a live URL.
The proxy must preserve the `Host` header and set `X-Forwarded-Proto https`. TLS
configuration, certificate issuance and DNS are deployment-specific and are **not** included
in this repository. Do not expose port `8080` publicly as a substitute for TLS.

## 5. First-run bootstrap

The production database starts empty. There is no production seed and no default account.
Registration through the public API always creates a `reader`; the supported administrator
path for this release is the bootstrap bearer token in `ADMIN_API_TOKEN`. Store it in your
secret manager, never in the frontend build or browser storage. Rotate it by changing `.env`,
recreating the API/worker containers, and invalidating old copies.

If your deployment requires an `admin` user session in addition to the bootstrap token,
assign that role through a controlled database operation under your own access policy. There
is no public endpoint that grants the admin role. Do not add a default admin account or a
role-changing debug endpoint to make bootstrap easier.

## 6. Environment reference

| Variable | Production requirement |
|---|---|
| `APP_ENV` | `production` |
| `DEBUG` | `false` (startup rejects `true`) |
| `ENABLE_API_DOCS` | `false` (startup rejects `true`) |
| `ADMIN_API_TOKEN` | Required, at least 32 random characters |
| `POSTGRES_PASSWORD` | Required; no default |
| `POSTGRES_HOST` | `db` under Compose |
| `DATABASE_URL` | Optional full override; its password must be at least 16 characters |
| `CORS_ORIGINS` | Explicit HTTPS origin(s), never `*` |
| `REDIS_URL` | `redis://redis:6379/0` under Compose |
| `DOCUMENT_STORAGE_PATH` | Absolute path; `/app/var/documents` in the image |
| `WEB_CONCURRENCY` | API worker processes; keep total DB connections below PostgreSQL's limit |
| `CELERY_CONCURRENCY` | Worker concurrency; start at 2 |
| `LOG_FORMAT` | `json` |
| `FORWARDED_ALLOW_IPS` | Trusted proxy address, or `*` only on the private Compose network |

The complete list and defaults are in [.env.production.example](../.env.production.example)
and [setup.md](setup.md).

## 7. Verification

Every command below must pass on the target host before the release is called deployed.
Run them from the repository root with `.env` present.

```bash
# 1. Container state and health
docker compose ps
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/healthz').read().decode())"
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read().decode())"

# 2. Readiness includes PostgreSQL and Redis. Expect HTTP 200 and both checks "ok".
curl -fsS http://127.0.0.1:8000/readyz

# 3. Frontend is served and the SPA fallback works.
curl -fsS http://127.0.0.1:8080/nginx-health
curl -fsS http://127.0.0.1:8080/ | grep -q '<div id="root">'

# 4. Documentation endpoints are absent in production.
test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/docs)" = "404"

# 5. Migration state is at head.
docker compose run --rm migrate alembic current

# 6. Worker answers a broker round trip.
docker compose exec worker celery -A app.workers.celery_app.celery_app inspect ping --timeout 5

# 7. Logs are parseable JSON and carry request identifiers.
docker compose logs --no-color api | tail -20
```

Then perform an authenticated browser smoke test through the **public TLS hostname**:
register a test account, sign in, load the scheme directory, open a scheme, open a verified
change and its evidence, create a saved scheme, and sign out. Check the browser console and
network panel for failed requests. Do not use real applicant data for this test.

The health check alone does not prove the application works; the authenticated journey and
the TLS origin must both be checked.

## 8. Release checklist

Use a copy of this checklist per release. Leave an item unchecked rather than claiming an
outcome that was not observed.

- [ ] Release commit/tag identified and CI is green for that exact revision.
- [ ] Backend tests, Ruff format/check and frontend typecheck/lint/build passed.
- [ ] PostgreSQL migration job passed in CI and `migrate` exited `0` on the host.
- [ ] Production `.env` is `chmod 600`, untracked, and contains no `REPLACE_ME` values.
- [ ] `ADMIN_API_TOKEN` and `POSTGRES_PASSWORD` are unique, randomly generated and stored in the secret manager.
- [ ] API documentation is disabled; `/docs` and `/openapi.json` return 404.
- [ ] Images were built from the release revision and their digests were recorded.
- [ ] `docker compose ps` shows healthy `db`, `redis`, `api`, `worker` and `frontend`.
- [ ] `/healthz`, `/readyz`, frontend `/nginx-health` and the SPA return the expected responses.
- [ ] Worker `inspect ping` succeeds and `beat` is running without traceback loops.
- [ ] Structured JSON logs are arriving at the log destination; no secrets or applicant data appear.
- [ ] TLS hostname, certificate chain, HSTS and security headers were checked at the public origin.
- [ ] Account registration, sign-in, scheme browsing, evidence view and sign-out were exercised through TLS.
- [ ] Administrator token access was checked and applicant access to admin routes returns `403`.
- [ ] A backup was taken **after** the release and a restore was tested in a separate environment.
- [ ] Rollback procedure and previous image digests are recorded.
- [ ] Any unresolved risk is written in the release notes; no deployment success is claimed before this checklist passes.

## 9. Rollback

Application rollback uses the previously recorded image tag; database migrations are
forward-only in shared environments. If a migration is incompatible:

1. Stop `api`, `worker`, `beat` and `frontend`.
2. Restore the pre-release PostgreSQL backup and the matching document-volume backup.
3. Start the previous image tag with the restored database.
4. Verify `/healthz`, `/readyz`, the authenticated journey and worker connectivity.
5. Record the incident and do not run an untested production `alembic downgrade`.

A database restore destroys data written after the backup. Get explicit authorization before
restoring over production; prefer a forward fix whenever data preservation matters.
