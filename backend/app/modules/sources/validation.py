"""URL and domain validation for official sources.

These checks reject obviously unsafe input; they do not establish that a host is
genuinely official. That claim requires an administrator's recorded review and
approval, which is enforced separately.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from app.core.errors import RegistryError

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_domain(value: str) -> str:
    """Return a bare lowercase hostname or raise ``ValueError``.

    Used inside Pydantic validators, so the error surfaces as HTTP 422 with a
    field location.
    """
    candidate = value.strip().lower().rstrip(".")
    if not candidate or len(candidate) > 253:
        raise ValueError("Domain must be a hostname between 1 and 253 characters.")
    if "://" in candidate or "/" in candidate or ":" in candidate or "@" in candidate:
        raise ValueError("Enter a bare hostname such as education.example.gov.in.")
    if candidate.startswith("*") or ".." in candidate:
        raise ValueError("Wildcards and empty labels are not allowed.")
    labels = candidate.split(".")
    if len(labels) < 2:
        raise ValueError("Domain must contain at least two labels.")
    for label in labels:
        if not _LABEL.match(label):
            raise ValueError(f"Invalid domain label: {label!r}.")
    return candidate


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _within(host: str, domains: list[str]) -> bool:
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def has_government_suffix(host: str, suffixes: list[str]) -> bool:
    if not suffixes:
        return True
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in suffixes)


def assert_government_suffix(domain: str, suffixes: list[str]) -> None:
    if not has_government_suffix(domain, suffixes):
        raise RegistryError(
            422,
            "domain_suffix_not_allowed",
            (
                f"{domain!r} does not end with an approved government or education "
                "domain suffix. Sources must be verified official domains."
            ),
        )


def validate_base_url(url: str, domains: list[str], suffixes: list[str]) -> str:
    """Validate and return the canonical base URL."""
    candidate = url.strip()
    if any(
        ord(character) < 32 or ord(character) == 127 or character == "\\" for character in candidate
    ):
        raise RegistryError(
            422,
            "invalid_source_url",
            "Source URLs must not contain control characters or backslashes.",
        )
    parsed = urlparse(candidate)

    if parsed.scheme != "https":
        raise RegistryError(422, "insecure_source_url", "Source URLs must use https.")
    if parsed.username or parsed.password:
        raise RegistryError(422, "url_credentials", "URLs must not embed credentials.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise RegistryError(422, "invalid_source_url", "The URL port is invalid.") from exc
    if port not in (None, 443):
        raise RegistryError(422, "invalid_source_url", "Only the default https port is allowed.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise RegistryError(422, "invalid_source_url", "The URL must include a hostname.")
    if host == "localhost" or host.endswith(".localhost") or _is_ip(host):
        raise RegistryError(
            422, "invalid_source_url", "IP addresses and localhost are not allowed."
        )
    if not _within(host, domains):
        raise RegistryError(
            422,
            "domain_not_allowlisted",
            "The URL host is not covered by the source's allowed_domains.",
        )
    if not has_government_suffix(host, suffixes):
        raise RegistryError(
            422,
            "domain_suffix_not_allowed",
            "The URL host does not end with an approved government or education suffix.",
        )
    return candidate


def validate_listing_urls(
    listing_urls: dict[str, Any], domains: list[str], suffixes: list[str]
) -> None:
    """Validate every URL-shaped value found in the discovery configuration."""
    seen = 0

    def walk(value: Any) -> None:
        nonlocal seen
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and value.strip().lower().startswith(("http://", "https://")):
            seen += 1
            if seen > 50:
                raise RegistryError(
                    422,
                    "too_many_listing_urls",
                    "At most 50 discovery URLs may be configured.",
                )
            validate_base_url(value, domains, suffixes)

    walk(listing_urls)
