"""Ingestion errors share the registry error envelope."""

from __future__ import annotations

import uuid

from app.core.errors import RegistryError


class IngestionError(RegistryError):
    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        attempt_id: uuid.UUID | None = None,
    ) -> None:
        super().__init__(status_code, code, detail)
        self.attempt_id = attempt_id
