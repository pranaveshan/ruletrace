# Production architecture

This document describes the code and Compose topology that exist in this repository. It is
not a claim that the stack has been deployed. Product scope, non-negotiable constraints and
the design baseline remain in [architecture.md](architecture.md).

## 1. Runtime topology

```mermaid
flowchart TB
  Client[Browser] -->|HTTPS| Proxy[TLS reverse proxy<br/>deployment-specific]
  Proxy -->|127.0.0.1:8080| Web[frontend<br/>nginx + React build]
  Web -->|/api /healthz /readyz| API[FastAPI api<br/>uvicorn workers]
  API --> DB[(PostgreSQL 16<br/>pgdata volume)]
  API --> Redis[(Redis 7<br/>append-only redisdata volume)]
  API --> Docs[(document volume<br/>content-addressed files)]
  Worker[Celery worker] --> DB
  Worker --> Redis
  Worker --> Docs
  Beat[Celery beat] --> Redis
  Worker -->|approved HTTPS sources| Sources[Official source sites]
```

Only the TLS proxy should be publicly reachable. Compose binds PostgreSQL, Redis, API and
frontend ports to `127.0.0.1`.

## 2. Components

| Component | Image / process | Responsibility | State |
|---|---|---|---|
| `frontend` | `ruletrace-frontend` / nginx | serves immutable Vite assets, SPA fallback, same-origin proxy, security headers | stateless |
| `api` | `ruletrace-backend` / uvicorn | authentication, applicant portal, catalog reads, admin review, ingestion/extraction APIs, readiness | no local durable state |
| `worker` | same backend image / Celery worker | registered ingestion, rule-extraction and health tasks; same service layer as API | reads/writes PostgreSQL, Redis, documents |
| `beat` | same backend image / Celery beat | scheduler process; **no schedule is defined by default** | scheduler metadata only |
| `migrate` | same backend image / Alembic | one-shot schema upgrade before API/worker startup | PostgreSQL schema |
| `db` | PostgreSQL 16 | system of record for users, sources, documents, versions, rules, changes and assessments | `pgdata` named volume |
| `redis` | Redis 7 | Celery broker/result backend and readiness dependency | `redisdata` AOF volume; not a source of truth |
| TLS proxy | not included | certificate termination and public host routing | deployment-specific |

The same backend image is used for `api`, `migrate`, `worker` and `beat`; this keeps migration
and task code versioned with the API. Role is selected by the container command.

## 3. Request and data flow

### Applicant API

1. Browser loads the SPA from nginx.
2. Browser calls `/api/v1/...` on the same origin.
3. nginx proxies to `api:8000`, preserving the path and forwarding proxy headers.
4. FastAPI authenticates the bearer session, enforces role and ownership, and reads/writes
   PostgreSQL. Structured access logs include the request ID and status.
5. Readiness is separate: `readyz` checks PostgreSQL and Redis and returns `503` if either is
   unavailable.

### Ingestion and review

1. An administrator registers an approved source and submits an official URL.
2. The API validates the source, fetches the document with size/time/redirect controls,
   stores the immutable bytes in the document volume, and records the version and extraction
   run in PostgreSQL.
3. Deterministic extraction creates candidate rules and evidence spans. A human reviewer
   verifies candidates before they can be published.
4. Version comparison produces change sets. Publication gates require a reviewed set,
   approved source, verified substantive changes and valid evidence.
5. The worker exposes the same ingestion and extraction tasks for scheduled or backfill use;
   beat has no schedule in this release, so nothing is enqueued automatically.

## 4. Persistence and recovery boundaries

| Store | Contents | Backup expectation |
|---|---|---|
| PostgreSQL `pgdata` | authoritative application data, audit chain, sessions, assessments | consistent `pg_dump`; restore-tested |
| Document volume `documents` | original document bytes addressed by hash | archive with the database; ownership `10001:10001` |
| Redis `redisdata` | broker/cache and in-flight task metadata | not authoritative; rebuild/re-enqueue after loss |
| Container filesystem | application code only | immutable image; no business data |

Backup and restore commands are in [operations.md](operations.md). A database-only backup is
insufficient because evidence points at document bytes; a document-only backup is equally
insufficient.

## 5. Security boundaries

- **Internet → TLS proxy:** untrusted clients; terminate TLS, rate-limit at the edge, and do
  not expose the raw API/frontend ports.
- **Frontend nginx → API:** private Compose network. API binds to loopback on the host.
- **API → PostgreSQL/Redis:** credentials from environment; never embedded in images.
- **Worker → official sources:** HTTPS allowlist and source approval gate; document parsing is
  treated as hostile input.
- **Applicant vs administrator:** separate authorization checks; administrator routes reject
  ordinary sessions with `403`; applicant data is owner-scoped.
- **Build/release:** `.env` is ignored; production rejects empty or short credentials,
  debug mode and API documentation.

The frontend currently stores session tokens in browser storage; that is recorded as a
residual risk in the threat model and release notes. No eligibility determination is exposed.

## 6. Failure behaviour

| Failure | Behaviour |
|---|---|
| PostgreSQL down | `/readyz` returns 503; dependent API requests fail closed; Compose health degrades |
| Redis down | `/readyz` returns 503; workers cannot consume; API remains able to reject readiness |
| Migration failure | `migrate` exits non-zero; API/worker do not start because of `service_completed_successfully` |
| Worker down | API stays available; queued background work waits; worker health check fails |
| Frontend process down | nginx health fails; TLS proxy returns an error; API remains private |
| Document volume missing | evidence/download paths fail; database references remain, so restore the archive |
| Bad release | previous image tag plus pre-release database/document backup; see deployment rollback |

## 7. Operational assumptions

- Single-host deployment is the supported release shape. Horizontal scaling requires shared
  document storage, external PostgreSQL/Redis, sticky session considerations and a distributed
  rate limiter.
- TLS, DNS, certificate renewal, off-host backup storage and log aggregation are provided by
  the deployment environment, not by this repository.
- The default `FORWARDED_ALLOW_IPS=*` is safe only while the API port is loopback-only and
  reached through the bundled proxy. Change it if that topology changes.
- No source is monitored automatically in this release. Human approval and review remain the
  publication gate.
