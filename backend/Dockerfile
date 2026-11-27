FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --create-home appuser

COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install --no-cache-dir .

COPY alembic ./alembic
COPY alembic.ini ./

# The named document volume is mounted here. Creating it as the runtime user
# before the volume is first attached gives the non-root process write access.
RUN mkdir -p /app/var/documents && chown -R appuser:appuser /app/var

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"

STOPSIGNAL SIGTERM

# One image serves both roles:
#   API:     docker run ... uvicorn app.main:app ...
#   worker:  docker run ... celery -A app.workers.celery_app.celery_app worker ...
# WEB_CONCURRENCY controls the API process count; keep it below the DB pool total.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --workers \"${WEB_CONCURRENCY:-2}\" --no-access-log"]
