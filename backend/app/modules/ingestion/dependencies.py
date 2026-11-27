"""Injectable construction of ingestion collaborators."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.modules.ingestion.extractor import PdfExtractor
from app.modules.ingestion.fetcher import ApprovedFetcher
from app.modules.ingestion.storage import LocalDocumentStore


def get_fetcher(request: Request) -> ApprovedFetcher:
    return ApprovedFetcher(request.app.state.settings)


def get_document_store(request: Request) -> LocalDocumentStore:
    return LocalDocumentStore(request.app.state.settings.document_storage_path)


def get_extractor() -> PdfExtractor:
    return PdfExtractor()


def get_ingestion_settings(request: Request) -> Settings:
    return request.app.state.settings
