"""Unit tests: storage confinement, fetch policy, PDF extraction."""

from __future__ import annotations

import hashlib

import httpx
import pytest

from app.core.config import Settings
from app.modules.ingestion.extractor import ExtractionError, PdfExtractor
from app.modules.ingestion.fetcher import ApprovedFetcher, FetchError
from app.modules.ingestion.storage import LocalDocumentStore, StorageError
from tests.pdf_factory import make_encrypted_pdf, make_pdf

URL = "https://scholarships.education.example.gov.in/notice.pdf"
DOMAINS = ["education.example.gov.in"]


def pdf_fetcher(settings: Settings, handler) -> ApprovedFetcher:
    return ApprovedFetcher(
        settings,
        transport=httpx.MockTransport(handler),
        resolver=lambda host: ["93.184.216.34"],
        sleep=lambda seconds: None,
    )


# --- storage --------------------------------------------------------------


def test_store_roundtrip_is_content_addressed(tmp_path) -> None:
    store = LocalDocumentStore(tmp_path)
    data = make_pdf(["Fixture page"])
    digest = hashlib.sha256(data).hexdigest()

    key = store.write(data, digest)

    assert key == f"{digest[:2]}/{digest[2:4]}/{digest}.pdf"
    assert store.read(key, digest) == data
    assert (tmp_path / key).is_file()


def test_store_is_idempotent_for_identical_content(tmp_path) -> None:
    store = LocalDocumentStore(tmp_path)
    data = make_pdf(["Same"])
    digest = hashlib.sha256(data).hexdigest()

    assert store.write(data, digest) == store.write(data, digest)


def test_store_rejects_path_traversal(tmp_path) -> None:
    store = LocalDocumentStore(tmp_path)

    with pytest.raises(StorageError) as exc:
        store.read("../../etc/passwd", "a" * 64)

    assert exc.value.code == "invalid_storage_key"


def test_store_rejects_hash_mismatch(tmp_path) -> None:
    store = LocalDocumentStore(tmp_path)

    with pytest.raises(StorageError) as exc:
        store.write(b"not the hash", "b" * 64)

    assert exc.value.code == "hash_mismatch"


def test_store_detects_corrupted_artifact(tmp_path) -> None:
    store = LocalDocumentStore(tmp_path)
    data = make_pdf(["Original"])
    digest = hashlib.sha256(data).hexdigest()
    key = store.write(data, digest)
    (tmp_path / key).write_bytes(b"%PDF-1.4 tampered")

    with pytest.raises(StorageError) as exc:
        store.read(key, digest)

    assert exc.value.code == "artifact_corrupt"


# --- fetcher --------------------------------------------------------------


def test_fetcher_accepts_pdf_by_magic_bytes(settings: Settings) -> None:
    content = make_pdf(["Fetched"])
    fetcher = pdf_fetcher(
        settings,
        lambda request: httpx.Response(
            200, content=content, headers={"Content-Type": "application/pdf"}
        ),
    )

    result = fetcher.fetch(URL, DOMAINS)

    assert result.content == content
    assert result.content_type == "application/pdf"
    assert result.attempts == 1


def test_fetcher_rejects_non_pdf(settings: Settings) -> None:
    fetcher = pdf_fetcher(
        settings,
        lambda request: httpx.Response(200, content=b"<html>not a pdf</html>"),
    )

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "unsupported_content_type"
    assert exc.value.status_code == 415


def test_fetcher_rejects_explicit_non_pdf_content_type(settings: Settings) -> None:
    fetcher = pdf_fetcher(
        settings,
        lambda request: httpx.Response(
            200,
            content=make_pdf(["Disguised"]),
            headers={"Content-Type": "text/html; charset=utf-8"},
        ),
    )

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "unsupported_content_type"
    assert exc.value.status_code == 415


def test_fetcher_accepts_octet_stream_pdf(settings: Settings) -> None:
    content = make_pdf(["Served as bytes"])
    fetcher = pdf_fetcher(
        settings,
        lambda request: httpx.Response(
            200,
            content=content,
            headers={"Content-Type": "application/octet-stream"},
        ),
    )

    assert fetcher.fetch(URL, DOMAINS).content == content


def test_fetcher_rejects_unapproved_domain(settings: Settings) -> None:
    fetcher = pdf_fetcher(settings, lambda request: httpx.Response(200, content=b"%PDF-1.4"))

    with pytest.raises(FetchError) as exc:
        fetcher.fetch("https://evil.example.com/notice.pdf", DOMAINS)

    assert exc.value.status_code == 422


def test_fetcher_rejects_private_destination(settings: Settings) -> None:
    fetcher = ApprovedFetcher(
        settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"%PDF-1.4")),
        resolver=lambda host: ["10.0.0.7"],
        sleep=lambda seconds: None,
    )

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "forbidden_destination"


def test_fetcher_revalidates_redirects(settings: Settings) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://evil.example.com/x.pdf"})

    fetcher = pdf_fetcher(settings, handler)

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.status_code == 422
    assert len(calls) == 1


def test_fetcher_enforces_size_limit(settings: Settings) -> None:
    limited = settings.model_copy(update={"max_document_bytes": 1024})
    oversized = b"%PDF-1.4" + b"x" * 4096
    fetcher = pdf_fetcher(
        limited,
        lambda request: httpx.Response(
            200, content=oversized, headers={"Content-Type": "application/pdf"}
        ),
    )

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "document_too_large"
    assert exc.value.status_code == 413


def test_fetcher_retries_transient_failures(settings: Settings) -> None:
    content = make_pdf(["Retried"])
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=content)

    fetcher = pdf_fetcher(settings, handler)
    result = fetcher.fetch(URL, DOMAINS)

    assert calls["count"] == 3
    assert result.attempts == 3


def test_fetcher_reports_timeout_after_retries(settings: Settings) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out", request=request)

    fetcher = pdf_fetcher(settings, handler)

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "fetch_timeout"
    assert calls["count"] == settings.fetch_max_attempts


def test_fetcher_treats_404_as_permanent(settings: Settings) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(404)

    fetcher = pdf_fetcher(settings, handler)

    with pytest.raises(FetchError) as exc:
        fetcher.fetch(URL, DOMAINS)

    assert exc.value.code == "http_error"
    assert calls["count"] == 1


# --- extraction -----------------------------------------------------------


def test_extractor_preserves_page_boundaries(settings: Settings) -> None:
    data = make_pdf(
        ["This is the first page of the fixture document.", "This is the second page of it."]
    )

    result = PdfExtractor().extract(data, settings)

    assert result.page_count == 2
    assert result.ocr_page_count == 0
    assert result.pages[0].page_no == 1
    assert "first page of the fixture" in result.pages[0].text
    assert result.pages[1].page_no == 2
    assert "second page" in result.pages[1].text


def test_extractor_marks_blank_pages_as_scanned(settings: Settings) -> None:
    result = PdfExtractor().extract(make_pdf([None, None]), settings)

    assert result.page_count == 2
    assert result.ocr_page_count == 2
    assert all(page.is_scanned for page in result.pages)


def test_extractor_rejects_non_pdf(settings: Settings) -> None:
    with pytest.raises(ExtractionError) as exc:
        PdfExtractor().extract(b"<html>", settings)

    assert exc.value.code == "not_pdf"


def test_extractor_reports_unreadable_pdf(settings: Settings) -> None:
    with pytest.raises(ExtractionError) as exc:
        PdfExtractor().extract(b"%PDF-1.4 broken", settings)

    assert exc.value.code == "pdf_unreadable"


def test_extractor_refuses_encrypted_pdf(settings: Settings) -> None:
    with pytest.raises(ExtractionError) as exc:
        PdfExtractor().extract(make_encrypted_pdf(), settings)

    assert exc.value.code == "pdf_encrypted"


def test_extractor_enforces_page_limit(settings: Settings) -> None:
    limited = settings.model_copy(update={"max_pdf_pages": 1})

    with pytest.raises(ExtractionError) as exc:
        PdfExtractor().extract(make_pdf(["One", "Two"]), limited)

    assert exc.value.code == "too_many_pages"
