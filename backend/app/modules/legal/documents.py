"""Current legal document versions.

The version string is recorded against each acceptance and must be bumped here and
in the frontend document content whenever a document changes materially, so that
users are asked to accept the new version.
"""

from __future__ import annotations

TERMS_OF_SERVICE = "terms_of_service"
PRIVACY_POLICY = "privacy_policy"

LEGAL_DOCUMENTS: dict[str, dict[str, str]] = {
    TERMS_OF_SERVICE: {
        "version": "2026-11-27",
        "path": "/terms-of-service",
        "last_updated": "2026-11-27",
    },
    PRIVACY_POLICY: {
        "version": "2026-11-27",
        "path": "/privacy-policy",
        "last_updated": "2026-11-27",
    },
}

ACCEPTABLE_DOCUMENTS = (TERMS_OF_SERVICE, PRIVACY_POLICY)


def current_versions() -> dict[str, str]:
    return {document: meta["version"] for document, meta in LEGAL_DOCUMENTS.items()}
