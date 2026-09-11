"""Pluggable blob storage for ``Artifact`` rows.

Default backend keeps bytes in the ``blob_bytes`` column (current behavior).
Setting ``OTDZEN_ARTIFACT_STORAGE=filesystem`` writes blobs to
``OTDZEN_ARTIFACT_STORAGE_DIR`` (default ``var/artifacts``) keyed by
``storage_key`` and leaves ``blob_bytes`` empty — the DB row keeps metadata
and extracted text while large binaries live in the object store.

Adding an S3/R2 backend later only requires implementing ``ArtifactBlobStore``
and registering it in ``_backend()``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from packages.db.models import Artifact


class ArtifactBlobStore(Protocol):
    def put(self, key: str, blob: bytes) -> str: ...
    def get(self, key: str) -> bytes | None: ...
    def delete(self, key: str) -> None: ...


class DatabaseBlobStore:
    """No-op backend: bytes live on the row itself."""

    def put(self, key: str, blob: bytes) -> str:
        return key

    def get(self, key: str) -> bytes | None:
        return None

    def delete(self, key: str) -> None:
        return None


class FilesystemBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(ch for ch in key if ch.isalnum() or ch in "-_")
        return self._root / f"{safe}.bin"

    def put(self, key: str, blob: bytes) -> str:
        self._path(key).write_bytes(blob)
        return key

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        return path.read_bytes() if path.exists() else None

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def artifact_storage_backend() -> ArtifactBlobStore:
    backend = os.getenv("OTDZEN_ARTIFACT_STORAGE", "database").strip().lower()
    if backend == "filesystem":
        root = Path(os.getenv("OTDZEN_ARTIFACT_STORAGE_DIR", "var/artifacts"))
        return FilesystemBlobStore(root)
    return DatabaseBlobStore()


def external_blob_storage_enabled() -> bool:
    return not isinstance(artifact_storage_backend(), DatabaseBlobStore)


def persist_artifact_blob(storage_key: str, blob: bytes) -> bytes:
    """Store ``blob`` in the configured backend.

    Returns the bytes to persist in ``blob_bytes`` — empty when an external
    backend holds the payload.
    """
    backend = artifact_storage_backend()
    if isinstance(backend, DatabaseBlobStore):
        return blob
    backend.put(storage_key, blob)
    return b""


def load_artifact_blob(artifact: Artifact) -> bytes:
    if artifact.blob_bytes:
        return artifact.blob_bytes
    if artifact.storage_key:
        backend = artifact_storage_backend()
        blob = backend.get(artifact.storage_key)
        if blob is not None:
            return blob
    return b""
