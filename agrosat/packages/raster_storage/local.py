"""Local-filesystem implementation of the storage contract.

Used for development and tests. Objects are written atomically (temporary file
plus rename) so a crash never leaves a half-written object, and metadata is
persisted in a sidecar JSON file next to the object.

Path safety is enforced twice: keys are validated by
`raster_storage.base.validate_object_key`, and the resolved path is checked to
be inside the storage root before any read or write.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from raster_storage.base import (
    IntegrityError,
    ObjectNotFound,
    StorageBackend,
    StoredObject,
    sha256_bytes,
    validate_object_key,
)

METADATA_SUFFIX = ".meta.json"


class LocalFileSystemStorage(StorageBackend):
    """Store raster objects under a local directory."""

    name = "local"

    def __init__(self, root: Path | str) -> None:
        self._root = Path(root).expanduser().resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        """The storage root directory."""
        return self._root

    def _path_for(self, key: str) -> Path:
        """Resolve `key` to a path inside the storage root.

        The containment check is the second line of defence against path
        traversal: even a key that somehow bypassed validation cannot escape.
        """
        safe_key = validate_object_key(key)
        candidate = (self._root / safe_key).resolve()
        if not candidate.is_relative_to(self._root):
            raise ValueError(f"object key escapes the storage root: {key!r}")
        return candidate

    def _metadata_path(self, path: Path) -> Path:
        return path.with_name(path.name + METADATA_SUFFIX)

    def put_bytes(
        self, key: str, data: bytes, *, metadata: dict[str, Any] | None = None
    ) -> StoredObject:
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        checksum = sha256_bytes(data)

        handle, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".part")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():  # pragma: no cover - only on write failure
                tmp_path.unlink()

        stored_metadata = dict(metadata or {})
        stored_metadata.setdefault("checksum_sha256", checksum)
        stored_metadata["byte_size"] = len(data)
        stored_metadata["stored_at"] = datetime.now(UTC).isoformat()
        self._metadata_path(path).write_text(
            json.dumps(stored_metadata, indent=2, sort_keys=True), encoding="utf-8"
        )

        return StoredObject(
            key=key,
            backend=self.name,
            size=len(data),
            checksum_sha256=checksum,
            modified_at=stored_metadata["stored_at"],
            metadata=stored_metadata,
        )

    def _read_metadata(self, path: Path) -> dict[str, Any]:
        metadata_path = self._metadata_path(path)
        if not metadata_path.is_file():
            return {}
        try:
            return json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):  # pragma: no cover - corrupt sidecar
            return {}

    def get_bytes(self, key: str, *, verify: bool = True) -> bytes:
        path = self._path_for(key)
        if not path.is_file():
            raise ObjectNotFound(f"object not found: {key}")
        data = path.read_bytes()
        if verify:
            self._verify_bytes(path, data)
        return data

    def _verify_bytes(self, path: Path, data: bytes) -> str:
        metadata = self._read_metadata(path)
        expected = metadata.get("checksum_sha256")
        actual = sha256_bytes(data)
        if expected and expected != actual:
            raise IntegrityError(
                f"checksum mismatch for {path.name}: expected {expected}, got {actual}"
            )
        return actual

    def head(self, key: str) -> StoredObject:
        path = self._path_for(key)
        if not path.is_file():
            raise ObjectNotFound(f"object not found: {key}")
        metadata = self._read_metadata(path)
        stat = path.stat()
        return StoredObject(
            key=key,
            backend=self.name,
            size=stat.st_size,
            checksum_sha256=str(metadata.get("checksum_sha256", "")),
            modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
            metadata=metadata,
        )

    def exists(self, key: str) -> bool:
        try:
            return self._path_for(key).is_file()
        except ValueError:
            return False

    def delete(self, key: str) -> None:
        path = self._path_for(key)
        metadata_path = self._metadata_path(path)
        if path.is_file():
            path.unlink()
        if metadata_path.is_file():
            metadata_path.unlink()

    def open(self, key: str) -> BinaryIO:
        path = self._path_for(key)
        if not path.is_file():
            raise ObjectNotFound(f"object not found: {key}")
        return path.open("rb")

    def verify(self, key: str) -> StoredObject:
        """Recompute the checksum of a stored object and compare it."""
        path = self._path_for(key)
        if not path.is_file():
            raise ObjectNotFound(f"object not found: {key}")
        data = path.read_bytes()
        actual = self._verify_bytes(path, data)
        metadata = self._read_metadata(path)
        return StoredObject(
            key=key,
            backend=self.name,
            size=len(data),
            checksum_sha256=actual,
            metadata=metadata,
        )
