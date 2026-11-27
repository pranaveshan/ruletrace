"""Shared domain error type."""

from __future__ import annotations


class RegistryError(Exception):
    """A business-rule failure with an explicit HTTP status and stable code."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail
