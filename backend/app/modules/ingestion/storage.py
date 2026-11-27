"""Content-addressed local document storage.

Files are stored outside any web root under a hash-derived key, with no
user-supplied path component. Keys are validated against a strict pattern and the
resolved path must remain inside the configured root, which prevents traversal.

This module never executes or interprets stored bytes.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path

_KEY_PATTERN = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{64}\.pdf$")


class StorageError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class LocalDocumentStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def key_for(self, sha256: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise StorageError("invalid_hash", "A SHA-256 hex digest is required.")
        return f"{sha256[:2]}/{sha256[2:4]}/{sha256}.pdf"

    def _path_for(self, key: str) -> Path:
        if not _KEY_PATTERN.fullmatch(key):
            raise StorageError("invalid_storage_key", "Storage keys must be generated digests.")
        candidate = (self.root / key).resolve()
        if not candidate.is_relative_to(self.root):
            raise StorageError("path_traversal", "Resolved path escapes the storage root.")
        return candidate

    def write(self, data: bytes, sha256: str) -> str:
        """Store bytes atomically. Returns the storage key. Never overwrites content."""
        if hashlib.sha256(data).hexdigest() != sha256:
            raise StorageError("hash_mismatch", "The supplied digest does not match the content.")

        key = self.key_for(sha256)
        destination = self._path_for(key)
        destination.parent.mkdir(parents=True, exist_ok=True)

        if destination.exists():
            if destination.stat().st_size == len(data):
                return key
            raise StorageError(
                "storage_collision",
                "A different object already exists at this content-addressed key.",
            )

        temp_dir = self.root / ".tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_path = temp_dir / f"{uuid.uuid4().hex}.part"
        try:
            with temp_path.open("xb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, destination)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
        return key

    def read(self, key: str, expected_sha256: str) -> bytes:
        path = self._path_for(key)
        if not path.is_file():
            raise StorageError("artifact_missing", "The stored artifact is missing.")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise StorageError(
                "artifact_corrupt", "The stored artifact does not match its recorded digest."
            )
        return data
