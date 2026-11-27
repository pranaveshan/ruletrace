"""Schemas for the applicant scheme directory."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

SchemeLevel = Literal["central", "state", "ut", "institution"]
SchemeStatus = Literal["active", "discontinued", "unknown"]


class SchemeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_key: str
    name: str
    administering_body: str
    level: str
    state_code: str | None
    status: str
    is_fictional: bool
    saved: bool = False


class SchemeSourceRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    base_url: str
    trust_tier: str
    approved_at: datetime | None


class SchemeDetail(SchemeSummary):
    source_count: int = 0
    document_count: int = 0
    sources: list[SchemeSourceRef] = []


class SchemeListResponse(BaseModel):
    items: list[SchemeSummary]
    total: int
    limit: int
    offset: int


class SavedSchemeRead(BaseModel):
    id: uuid.UUID
    scheme_id: uuid.UUID
    scheme_key: str
    name: str
    created_at: datetime
