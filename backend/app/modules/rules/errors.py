"""Rule-extraction domain errors."""

from __future__ import annotations

from app.core.errors import RegistryError


class RuleError(RegistryError):
    """A rule pipeline failure with a stable code and explicit HTTP status."""
