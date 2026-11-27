"""Allowlisted HTTP fetcher for PDF documents.

Safety properties:

* only https URLs on the source's approved domains are requested;
* the hostname is resolved and every resolved address must be globally routable,
  blocking loopback, private, link-local and metadata destinations (SSRF);
* redirects are not followed automatically: each hop is re-validated and resolved;
* responses are streamed with a hard byte cap and validated by magic bytes;
* nothing is executed, and the caller receives bytes only.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import Settings
from app.core.errors import RegistryError
from app.modules.sources.validation import validate_base_url

PDF_MAGIC = b"%PDF-"
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
# Sources commonly serve PDFs as octet-stream; an explicit non-PDF type is refused.
ALLOWED_DECLARED_TYPES = frozenset(
    {"application/pdf", "application/x-pdf", "application/octet-stream"}
)


class FetchError(Exception):
    def __init__(
        self,
        code: str,
        detail: str,
        *,
        status_code: int = 502,
        retryable: bool = False,
        attempts: int = 1,
        final_url: str | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        self.attempts = attempts
        self.final_url = final_url
        self.http_status = http_status


@dataclass(frozen=True)
class FetchedDocument:
    content: bytes
    final_url: str
    http_status: int
    content_type: str
    declared_content_type: str | None
    etag: str | None
    last_modified: str | None
    attempts: int


def default_resolver(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


class ApprovedFetcher:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._resolve = resolver or default_resolver
        self._sleep = sleep

    def fetch(self, url: str, allowed_domains: list[str]) -> FetchedDocument:
        validated = self._validate_url(url, allowed_domains)
        attempts = 0
        last_error: FetchError | None = None

        while attempts < self.settings.fetch_max_attempts:
            attempts += 1
            try:
                return self._fetch_with_redirects(validated, allowed_domains, attempts)
            except FetchError as exc:
                last_error = exc
                if not exc.retryable or attempts >= self.settings.fetch_max_attempts:
                    exc.attempts = attempts
                    raise
                self._sleep(min(0.5 * (2 ** (attempts - 1)), 5.0))

        raise last_error or FetchError("fetch_failed", "The document could not be retrieved.")

    def _validate_url(self, url: str, allowed_domains: list[str]) -> str:
        if len(url) > 2000:
            raise FetchError("invalid_source_url", "The URL is too long.", status_code=422)
        try:
            validated = validate_base_url(
                url, allowed_domains, self.settings.source_domain_suffix_list
            )
        except RegistryError as exc:
            raise FetchError(exc.code, exc.detail, status_code=422) from exc
        if not validated.startswith("https://"):
            raise FetchError("insecure_source_url", "Only https is allowed.", status_code=422)
        return validated

    def _assert_public_destination(self, url: str) -> None:
        host = (urlparse(url).hostname or "").lower()
        try:
            addresses = self._resolve(host)
        except OSError as exc:
            raise FetchError(
                "dns_resolution_failed",
                "The source hostname could not be resolved.",
                retryable=True,
            ) from exc

        if not addresses:
            raise FetchError(
                "dns_resolution_failed", "The source hostname resolved to no addresses."
            )
        for address in addresses:
            try:
                parsed = ipaddress.ip_address(address)
            except ValueError as exc:
                raise FetchError(
                    "invalid_destination", "The source resolved to an invalid address."
                ) from exc
            if not parsed.is_global:
                raise FetchError(
                    "forbidden_destination",
                    "The source resolves to a non-public address; the request was blocked.",
                    status_code=422,
                )

    def _fetch_with_redirects(
        self, url: str, allowed_domains: list[str], attempts: int
    ) -> FetchedDocument:
        current = url

        with httpx.Client(
            transport=self._transport,
            timeout=httpx.Timeout(self.settings.fetch_timeout_seconds),
            follow_redirects=False,
            headers={"User-Agent": self.settings.http_user_agent, "Accept": "application/pdf"},
        ) as client:
            for _hop in range(self.settings.fetch_max_redirects + 1):
                self._assert_public_destination(current)

                try:
                    with client.stream("GET", current) as response:
                        status = response.status_code

                        if 300 <= status < 400:
                            location = response.headers.get("location")
                            if not location:
                                raise FetchError(
                                    "redirect_without_location",
                                    "The source returned a redirect without a destination.",
                                    http_status=status,
                                    final_url=current,
                                )
                            current = self._validate_url(
                                urljoin(current, location), allowed_domains
                            )
                            continue

                        if status in RETRYABLE_STATUSES:
                            raise FetchError(
                                "upstream_error",
                                f"The source returned HTTP {status}.",
                                retryable=True,
                                attempts=attempts,
                                final_url=current,
                                http_status=status,
                            )
                        if status >= 400:
                            raise FetchError(
                                "http_error",
                                f"The source returned HTTP {status}.",
                                attempts=attempts,
                                final_url=current,
                                http_status=status,
                            )

                        declared = response.headers.get("content-type")
                        declared_type = declared.split(";")[0].strip().lower() if declared else None
                        if (
                            declared_type is not None
                            and declared_type not in ALLOWED_DECLARED_TYPES
                        ):
                            raise FetchError(
                                "unsupported_content_type",
                                "Only PDF documents are accepted.",
                                status_code=415,
                                final_url=current,
                                http_status=status,
                            )
                        content_length = response.headers.get("content-length")
                        if content_length is not None:
                            try:
                                if int(content_length) > self.settings.max_document_bytes:
                                    raise FetchError(
                                        "document_too_large",
                                        "The document exceeds the configured size limit.",
                                        status_code=413,
                                        final_url=current,
                                        http_status=status,
                                    )
                            except ValueError:
                                pass

                        buffer = bytearray()
                        for chunk in response.iter_bytes():
                            buffer.extend(chunk)
                            if len(buffer) > self.settings.max_document_bytes:
                                raise FetchError(
                                    "document_too_large",
                                    "The document exceeds the configured size limit.",
                                    status_code=413,
                                    final_url=current,
                                    http_status=status,
                                )

                        content = bytes(buffer)
                        if not content:
                            raise FetchError(
                                "empty_document",
                                "The source returned an empty response.",
                                final_url=current,
                                http_status=status,
                            )
                        if not content.startswith(PDF_MAGIC):
                            raise FetchError(
                                "unsupported_content_type",
                                "Only PDF documents are accepted.",
                                status_code=415,
                                final_url=current,
                                http_status=status,
                            )

                        return FetchedDocument(
                            content=content,
                            final_url=current,
                            http_status=status,
                            content_type="application/pdf",
                            declared_content_type=declared_type,
                            etag=response.headers.get("etag"),
                            last_modified=response.headers.get("last-modified"),
                            attempts=attempts,
                        )
                except httpx.TimeoutException as exc:
                    raise FetchError(
                        "fetch_timeout",
                        "The source did not respond within the configured timeout.",
                        retryable=True,
                        attempts=attempts,
                        final_url=current,
                    ) from exc
                except httpx.TransportError as exc:
                    raise FetchError(
                        "transport_error",
                        "The source could not be reached.",
                        retryable=True,
                        attempts=attempts,
                        final_url=current,
                    ) from exc

        raise FetchError(
            "too_many_redirects",
            "The source redirected more times than allowed.",
            status_code=422,
            final_url=current,
        )


def describe_response(response: httpx.Response) -> dict[str, Any]:
    """Small helper used by tests."""
    return {"status": response.status_code, "headers": dict(response.headers)}
