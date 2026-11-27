"""Integration tests for ingestion and version management.

All documents and source records are fictional fixtures on reserved example hosts.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.ingestion.dependencies import get_document_store, get_fetcher
from app.modules.ingestion.fetcher import FetchedDocument, FetchError
from app.modules.ingestion.storage import LocalDocumentStore
from tests.pdf_factory import make_pdf

BASE = "/api/v1"
URL = "https://documents.education.example.gov.in/notices/fixture-notification.pdf"


def instant(value: str) -> datetime:
    """Compare timestamps regardless of SQLite dropping the UTC marker."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class FakeFetcher:
    def __init__(
        self,
        *,
        content: bytes | None = None,
        error: FetchError | None = None,
        final_url: str | None = None,
    ) -> None:
        self.content = content
        self.error = error
        self.final_url = final_url or URL
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def fetch(self, url: str, allowed_domains: list[str]) -> FetchedDocument:
        self.calls.append((url, tuple(allowed_domains)))
        if self.error is not None:
            raise self.error
        assert self.content is not None
        return FetchedDocument(
            content=self.content,
            final_url=self.final_url,
            http_status=200,
            content_type="application/pdf",
            declared_content_type="application/pdf",
            etag='"fixture-etag"',
            last_modified="Wed, 01 Jan 2026 00:00:00 GMT",
            attempts=1,
        )


def source_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "slug": "fixture-ingestion-portal",
        "name": "[FICTIONAL TEST FIXTURE] Ingestion Portal",
        "issuing_authority": "[FICTIONAL TEST FIXTURE] Example Department",
        "jurisdiction_level": "state",
        "state_code": "XX",
        "trust_tier": "T1",
        "source_type": "notification_portal",
        "base_url": "https://documents.education.example.gov.in/notices/",
        "allowed_domains": ["education.example.gov.in"],
        "discovery_mode": "listing_page",
        "listing_urls": {},
        "robots_policy_reviewed_at": "2026-11-01",
        "terms_review_notes": "Fictional fixture: retrieval permitted for tests.",
        "is_fictional": True,
    }
    payload.update(overrides)
    return payload


def approved_source(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    created = client.post(f"{BASE}/sources", json=source_payload(), headers=headers)
    assert created.status_code == 201, created.text
    approved = client.post(
        f"{BASE}/sources/{created.json()['id']}/approve",
        json={"reason": "Fictional fixture: robots and terms reviewed for ingestion tests."},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    return approved.json()


@pytest.fixture()
def store(tmp_path: Path) -> LocalDocumentStore:
    return LocalDocumentStore(tmp_path / "documents")


@pytest.fixture()
def api(client: TestClient, store: LocalDocumentStore) -> TestClient:
    client.app.dependency_overrides[get_document_store] = lambda: store
    return client


def use_fetcher(client: TestClient, fetcher: FakeFetcher) -> FakeFetcher:
    client.app.dependency_overrides[get_fetcher] = lambda: fetcher
    return fetcher


def ingest(
    client: TestClient,
    headers: dict[str, str],
    source_id: str,
    pdf: bytes,
    **overrides: Any,
) -> Any:
    use_fetcher(client, FakeFetcher(content=pdf))
    body = {
        "url": URL,
        "title": "[FICTIONAL TEST FIXTURE] Notification",
        "doc_type": "notification",
    }
    body.update(overrides)
    return client.post(f"{BASE}/sources/{source_id}/documents", json=body, headers=headers)


# --- happy path -----------------------------------------------------------


def test_ingest_stores_version_pages_and_hash(
    api: TestClient, admin_headers: dict[str, str], store: LocalDocumentStore
) -> None:
    source = approved_source(api, admin_headers)
    pdf = make_pdf(
        [
            "This is page one of the fictional fixture notification.",
            "This is page two of the fictional fixture notification.",
        ]
    )

    response = ingest(
        api,
        admin_headers,
        source["id"],
        pdf,
        published_at="2026-10-01",
        is_fictional=True,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "created"
    assert body["version"]["status"] == "extracted"
    assert body["version"]["page_count"] == 2
    assert body["version"]["ocr_page_count"] == 0
    assert body["version"]["content_sha256"] == hashlib.sha256(pdf).hexdigest()
    assert body["version"]["content_length"] == len(pdf)
    assert body["version"]["published_at"] == "2026-10-01"
    assert body["version"]["published_at_source"] == "operator"
    assert body["version"]["source_url"] == URL
    assert body["version"]["final_url"] == URL
    assert body["version"]["http_status"] == 200
    assert body["document"]["version_count"] == 1
    assert body["document"]["is_fictional"] is True
    assert body["attempt"]["outcome"] == "created"

    version_id = body["version"]["id"]
    page = api.get(f"{BASE}/document-versions/{version_id}/pages/1", headers=admin_headers)
    assert page.status_code == 200
    assert "page one of the fictional fixture" in page.json()["text"]

    detail = api.get(f"{BASE}/document-versions/{version_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert len(detail.json()["extraction_runs"]) == 1

    refreshed_source = api.get(f"{BASE}/sources/{source['id']}", headers=admin_headers).json()
    assert refreshed_source["last_successful_check_at"] is not None
    assert refreshed_source["last_observed_document_sha256"] == hashlib.sha256(pdf).hexdigest()

    stored_files = list(Path(store.root).rglob("*.pdf"))
    assert len(stored_files) == 1

    attempts = api.get(
        f"{BASE}/ingestion-attempts", params={"source_id": source["id"]}, headers=admin_headers
    )
    assert attempts.status_code == 200
    assert attempts.json()["items"][0]["outcome"] == "created"

    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_identical_content_is_not_a_new_version(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    source = approved_source(api, admin_headers)
    pdf = make_pdf(["Duplicate fixture"])

    first = ingest(api, admin_headers, source["id"], pdf)
    second = ingest(api, admin_headers, source["id"], pdf)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["outcome"] == "duplicate"
    assert second.json()["version"]["id"] == first.json()["version"]["id"]

    document = api.get(
        f"{BASE}/documents/{first.json()['document']['id']}", headers=admin_headers
    ).json()
    assert document["version_count"] == 1

    attempts = api.get(
        f"{BASE}/ingestion-attempts", params={"source_id": source["id"]}, headers=admin_headers
    ).json()
    assert [item["outcome"] for item in attempts["items"]] == ["duplicate", "created"]


def test_identical_content_under_another_url_is_a_duplicate(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    source = approved_source(api, admin_headers)
    pdf = make_pdf(["Same bytes"])

    ingest(api, admin_headers, source["id"], pdf)
    response = ingest(
        api,
        admin_headers,
        source["id"],
        pdf,
        url="https://documents.education.example.gov.in/notices/copy.pdf",
    )

    assert response.status_code == 200
    assert response.json()["outcome"] == "duplicate"
    assert api.get(f"{BASE}/documents", headers=admin_headers).json()["total"] == 1


def test_changed_content_creates_new_current_version(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    source = approved_source(api, admin_headers)
    first_pdf = make_pdf(["Original clause text"])
    second_pdf = make_pdf(["Revised clause text"])

    first = ingest(api, admin_headers, source["id"], first_pdf)
    second = ingest(api, admin_headers, source["id"], second_pdf)

    assert second.status_code == 201
    assert second.json()["version"]["version_no"] == 2
    assert second.json()["version"]["is_current"] is True
    assert second.json()["version"]["supersedes_version_id"] == first.json()["version"]["id"]

    document = api.get(
        f"{BASE}/documents/{first.json()['document']['id']}", headers=admin_headers
    ).json()
    assert document["version_count"] == 2
    versions = {item["version_no"]: item for item in document["versions"]}
    assert versions[1]["is_current"] is False
    assert versions[1]["content_sha256"] == hashlib.sha256(first_pdf).hexdigest()

    old_page = api.get(
        f"{BASE}/document-versions/{versions[1]['id']}/pages/1", headers=admin_headers
    )
    assert "Original clause text" in old_page.json()["text"]


def test_scanned_pdf_is_marked_for_ocr(api: TestClient, admin_headers: dict[str, str]) -> None:
    source = approved_source(api, admin_headers)

    response = ingest(api, admin_headers, source["id"], make_pdf([None, None]))

    assert response.status_code == 201
    body = response.json()
    assert body["version"]["status"] == "ocr_required"
    assert body["version"]["ocr_page_count"] == 2

    page = api.get(
        f"{BASE}/document-versions/{body['version']['id']}/pages/1", headers=admin_headers
    ).json()
    assert page["is_scanned"] is True


def test_extraction_failure_is_recorded_without_losing_the_version(
    api: TestClient, admin_headers: dict[str, str], store: LocalDocumentStore
) -> None:
    source = approved_source(api, admin_headers)

    response = ingest(api, admin_headers, source["id"], b"%PDF-1.4\nbroken fixture")

    assert response.status_code == 201
    version = response.json()["version"]
    assert version["status"] == "extraction_failed"
    assert version["extraction_error_code"] == "pdf_unreadable"
    assert response.json()["attempt"]["outcome"] == "extraction_failed"

    detail = api.get(f"{BASE}/document-versions/{version['id']}", headers=admin_headers).json()
    assert detail["extraction_runs"][0]["status"] == "failed"
    assert len(list(Path(store.root).rglob("*.pdf"))) == 1

    page = api.get(f"{BASE}/document-versions/{version['id']}/pages/1", headers=admin_headers)
    assert page.status_code == 404


# --- rejections -----------------------------------------------------------


def test_unsupported_content_is_rejected_and_recorded(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    source = approved_source(api, admin_headers)
    use_fetcher(
        api,
        FakeFetcher(
            error=FetchError(
                "unsupported_content_type", "Only PDF documents are accepted.", status_code=415
            )
        ),
    )

    response = api.post(
        f"{BASE}/sources/{source['id']}/documents",
        json={"url": URL},
        headers=admin_headers,
    )

    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_content_type"
    assert response.json()["attempt_id"]

    attempts = api.get(
        f"{BASE}/ingestion-attempts", params={"source_id": source["id"]}, headers=admin_headers
    ).json()
    assert attempts["items"][0]["outcome"] == "rejected"
    assert attempts["items"][0]["error_code"] == "unsupported_content_type"
    assert api.get(f"{BASE}/documents", headers=admin_headers).json()["total"] == 0


def test_oversized_document_is_rejected(api: TestClient, admin_headers: dict[str, str]) -> None:
    source = approved_source(api, admin_headers)
    use_fetcher(
        api,
        FakeFetcher(
            error=FetchError(
                "document_too_large",
                "The document exceeds the configured size limit.",
                status_code=413,
            )
        ),
    )

    response = api.post(
        f"{BASE}/sources/{source['id']}/documents",
        json={"url": URL},
        headers=admin_headers,
    )

    assert response.status_code == 413
    assert response.json()["code"] == "document_too_large"


def test_ingestion_requires_enabled_source(api: TestClient, admin_headers: dict[str, str]) -> None:
    created = api.post(f"{BASE}/sources", json=source_payload(), headers=admin_headers)
    assert created.status_code == 201

    response = api.post(
        f"{BASE}/sources/{created.json()['id']}/documents",
        json={"url": URL},
        headers=admin_headers,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "source_not_enabled"


def test_unknown_scheme_is_rejected(api: TestClient, admin_headers: dict[str, str]) -> None:
    source = approved_source(api, admin_headers)

    response = ingest(api, admin_headers, source["id"], make_pdf(["x"]), scheme_key="no-such")

    assert response.status_code == 422
    assert response.json()["code"] == "scheme_not_found"


def test_unknown_page_returns_404(api: TestClient, admin_headers: dict[str, str]) -> None:
    source = approved_source(api, admin_headers)
    body = ingest(api, admin_headers, source["id"], make_pdf(["Only page"])).json()

    response = api.get(
        f"{BASE}/document-versions/{body['version']['id']}/pages/9", headers=admin_headers
    )

    assert response.status_code == 404
    assert response.json()["code"] == "page_not_found"


# --- reprocessing ---------------------------------------------------------


def test_reprocess_adds_run_without_rewriting_the_version(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    source = approved_source(api, admin_headers)
    pdf = make_pdf(["This page is long enough to count as machine-readable text."])
    created = ingest(api, admin_headers, source["id"], pdf).json()
    version_id = created["version"]["id"]
    original_hash = created["version"]["content_sha256"]
    original_retrieved = created["version"]["retrieved_at"]
    first_run = created["version"]["latest_extraction_run_id"]

    response = api.post(f"{BASE}/document-versions/{version_id}/reprocess", headers=admin_headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outcome"] == "succeeded"
    assert body["run"]["id"] != first_run
    assert body["version"]["content_sha256"] == original_hash
    assert instant(body["version"]["retrieved_at"]) == instant(original_retrieved)
    assert body["version"]["latest_extraction_run_id"] == body["run"]["id"]

    detail = api.get(f"{BASE}/document-versions/{version_id}", headers=admin_headers).json()
    assert len(detail["extraction_runs"]) == 2
    assert detail["page_count"] == 1

    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_reprocess_reports_missing_artifact(
    api: TestClient, admin_headers: dict[str, str], store: LocalDocumentStore
) -> None:
    source = approved_source(api, admin_headers)
    created = ingest(api, admin_headers, source["id"], make_pdf(["Missing artifact"])).json()
    version_id = created["version"]["id"]

    for stored in Path(store.root).rglob("*.pdf"):
        stored.unlink()

    response = api.post(f"{BASE}/document-versions/{version_id}/reprocess", headers=admin_headers)

    assert response.status_code == 409
    assert response.json()["code"] == "artifact_missing"
