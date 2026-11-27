# Operations: health, logs, backups and recovery

This runbook assumes the Compose deployment in [deployment.md](deployment.md). It does not
provide a managed backup service. An operator must schedule, encrypt, monitor and restore-test
the backups described here.

## 1. Health model

| Probe | Meaning | Expected |
|---|---|---|
| `GET /healthz` on the API | Process liveness; does not touch dependencies | `200` with `status: ok` |
| `GET /readyz` on the API | PostgreSQL `SELECT 1` and Redis `PING` | `200` with both checks `ok`; `503` otherwise |
| `GET /nginx-health` on the frontend | Static frontend process is serving | `200` |
| `GET /healthz` through nginx | API reachability from the browser proxy | Forwarded API response |
| Compose health checks | Container-level liveness | `healthy` for `db`, `redis`, `api`, `worker`, `frontend` |

The worker probe runs `celery inspect ping`; it is healthy only when the worker can reach the
broker and answer. `beat` has no HTTP probe; inspect its logs and process state.

A healthy container does not prove that authentication, evidence publication or an applicant
journey works. Run the verification steps in the deployment guide after every release.

## 2. Structured logs

Set `LOG_FORMAT=json` in production. API logs are one JSON object per line on stdout with:

- `timestamp`, `level`, `logger`, `service`, `environment`
- `message`
- `request_id` when the line is emitted during a request
- `http_method`, `http_path`, `http_status`, `duration_ms` for access lines
- exception text for server-side faults

Request and response bodies, passwords, bearer tokens and applicant profile values must not be
logged. The API uses `X-Request-Id` correlation; pass a caller ID through if you have one.

Docker rotates local logs with `max-size: 10m` and `max-file: 3`. For production retention and
search, ship stdout to your log platform; do not rely on the Docker json-file driver as the
only log store. Worker and beat use the same configured handler; confirm their output is JSON
after deployment.

```bash
docker compose logs -f api
docker compose logs -f worker
docker compose logs --since=30m api | grep '"http_status": 500'
```

Logs can contain the path of a failed request. Treat them as operational data and restrict
access accordingly.

## 3. PostgreSQL backups

PostgreSQL is the system of record. Redis is a broker/cache and is not backed up as a source
of truth. Document bytes live in the `documents` volume and must be backed up with the
database so evidence references remain resolvable.

### 3.1 Consistent backup

For a consistent database/document pair, stop writers first:

```bash
docker compose stop frontend api worker beat
mkdir -p backups
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > "backups/ruletrace-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker run --rm \
  -v ruletrace_documents:/data:ro \
  -v "$PWD/backups:/backup" \
  alpine sh -c "tar czf /backup/documents-$(date -u +%Y%m%dT%H%M%SZ).tar.gz -C /data ."
docker compose start api worker beat frontend
```

Verify the Compose volume name before relying on this command; an overridden project name
changes the `ruletrace_documents` prefix:

```bash
docker volume ls | grep documents
```

The dump is a custom-format PostgreSQL archive. Record the application revision, migration
revision and image digests alongside it:

```bash
docker compose run --rm migrate alembic current
docker compose images
```

Encrypt backups before copying them off-host, restrict access, and retain multiple
generations. A backup that has never been restored is an untested assumption, not a recovery
plan.

### 3.2 Restore

Restoration overwrites the target database and document volume. Get explicit authorization;
take a fresh backup first. Use a separate host or a clearly identified maintenance window.

```bash
docker compose stop frontend api worker beat
# Substitute the chosen archive names.
docker compose exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
  < backups/ruletrace-YYYYMMDDTHHMMSSZ.dump
docker run --rm \
  -v ruletrace_documents:/data \
  -v "$PWD/backups:/backup" \
  alpine sh -c 'rm -rf /data/* && tar xzf /backup/documents-YYYYMMDDTHHMMSSZ.tar.gz -C /data && chown -R 10001:10001 /data'
docker compose up -d
```

Then verify:

```bash
docker compose ps
curl -fsS http://127.0.0.1:8000/readyz
docker compose run --rm migrate alembic current
docker compose exec worker celery -A app.workers.celery_app.celery_app inspect ping --timeout 5
```

Finally run the authenticated smoke journey and check that a known evidence page and quote
resolve. A database row count alone is not a recovery test.

### 3.3 Redis and queues

Redis AOF is enabled on the `redisdata` volume, but Redis is not the system of record. If it
is lost, queued work may need to be re-enqueued and in-flight tasks reconciled against
PostgreSQL. Do not restore Redis over a database backup unless you have checked that the task
IDs and application revisions match.

## 4. Recovery scenarios

| Scenario | Response |
|---|---|
| Migration container exits non-zero | Stop API/worker/beat; inspect `docker compose logs migrate`; fix forward in a new revision or restore the pre-release backup. Do not bypass with `create_all`. |
| API healthy but `/readyz` 503 | Check `docker compose ps db redis`, database credentials, disk space, and Redis connectivity. Do not remove the readiness check. |
| Worker unhealthy | Check `docker compose logs worker`, Redis health and `celery inspect ping`; restart only the worker service after diagnosing. |
| Frontend 502/504 | Check `api` health and nginx logs; the proxy target is the Compose DNS name `api:8000`. |
| Lost PostgreSQL volume | Restore the latest verified dump; recreate the stack; verify migrations and evidence. |
| Lost documents volume | Restore the matching document archive and apply ownership `10001:10001`; verify a known document/version. |
| Suspected credential exposure | Rotate `ADMIN_API_TOKEN` and the database password, recreate services, revoke sessions through the application/database process, and review access logs. |
| Bad application release | Revert to the previous image tag; if the schema is incompatible, restore the pre-release database and document backups. |

## 5. Backup policy to define

The repository cannot set your RPO/RTO. Before release, record:

- Backup frequency and retention; for example, daily full backups plus more frequent database
  dumps if the acceptable data loss window is shorter than a day.
- Encryption at rest and in transit, key ownership and rotation.
- Off-host/off-region destination and access control.
- Restore-test frequency and the last observed restore result.
- Alerting for failed backups, disk pressure and failed `/readyz`.

Without a restore test, state the backup as unverified. Do not report an RPO, RTO or recovery
success without a measured restore.

## 6. Routine checks

```bash
docker compose ps
docker compose logs --tail=100 api worker
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read().decode())"
docker compose run --rm migrate alembic current
```

Also check disk usage, PostgreSQL connection count, Redis memory, certificate expiry and the
age of the latest verified backup. These checks are operational prerequisites, not evidence
that the application is correct.
