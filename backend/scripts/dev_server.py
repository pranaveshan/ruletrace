"""Run the API against a local SQLite demo database.

The normal application requires PostgreSQL. This development-only entry point
keeps the same FastAPI app and overrides only the request session dependency so
the interface can be exercised without containers. It is never used in production.

Run from ``backend/``::

    python -m scripts.dev_server
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import uvicorn
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import get_db_session
from app.main import create_app
from scripts.dev_demo import DB_PATH, seed_database


def main() -> None:
    factory = seed_database(DB_PATH)
    admin_token = os.environ.get("RULETRACE_DEMO_ADMIN_TOKEN")
    if not admin_token or len(admin_token) < 12:
        raise SystemExit(
            "Set RULETRACE_DEMO_ADMIN_TOKEN to at least 12 characters before starting the demo."
        )
    settings = Settings(
        app_env="development",
        enable_api_docs=True,
        database_url=f"sqlite:///{DB_PATH.as_posix()}",
        admin_api_token=admin_token,
        rate_limit_enabled=False,
        log_format="console",
    )
    app = create_app(settings)

    def session_override() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = session_override

    print(f"RuleTrace demo API on http://127.0.0.1:8000 (SQLite: {DB_PATH})")
    print("Applicant and administrator accounts were seeded from the configured demo values.")
    print("Use the values supplied in RULETRACE_DEMO_PASSWORD and RULETRACE_DEMO_ADMIN_TOKEN.")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
