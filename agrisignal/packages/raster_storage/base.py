"""Storage contract and object-key rules.

Security notes:

* Object keys are POSIX-style, relative and validated. A key may never be
  absolute, contain a drive letter, or contain ``..`` segments, so a key can
  never escape the storage root (path traversal).
* Every object carries a SHA-256 checksum. It is computed on write and
  verified on read; a mismatch raises `IntegrityError` instead of silently
  returning corrupted bytes.
"""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, BinaryIO


class StorageError(RuntimeError):
    """Base class for storage failures."""


class InvalidObjectKey(StorageError, ValueError):
    """Raised when an object key is malformed or unsafe."""


class ObjectNotFound(StorageError, FileNotFoundError):
    """Raised when an object key does not exist in the backend."""


class IntegrityError(StorageError):
    """Raised when stored bytes do not match their recorded checksum."""


@dataclass(frozen=True)
class StoredObject:
    """Metadata about one stored object."""

    key: str
    backend: str
    size: int
    checksum_sha256: str
    modified_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$")
_UNSAFE_SEGMENT = re.compile(r"[^A-Za-z0-9._-]+")


def validate_object_key(key: str) -> str:
    """Validate an object key and return it normalised.

    Raises `InvalidObjectKey` for anything that could escape the storage root
    or address an unexpected location.
    """
    if not isinstance(key, str) or not key:
        raise InvalidObjectKey("object key must be a non-empty string")
    if key != key.strip():
        raise InvalidObjectKey("object key must not contain surrounding whitespace")
    if "\\" in key:
        raise InvalidObjectKey("object key must use '/' as separator")
    if key.startswith("/"):
        raise InvalidObjectKey("object key must be relative")
    if ":" in key:
        raise InvalidObjectKey("object key must not contain a drive letter or ':'")
    parts = PurePosixPath(key).parts
    if any(part in ("", ".", "..") for part in parts):
        raise InvalidObjectKey("object key must not contain empty or relative segments")
    if not _KEY_PATTERN.match(key):
        raise InvalidObjectKey(f"object key contains unsupported characters: {key!r}")
    return key


def sanitise_key_part(value: str) -> str:
    """Turn an arbitrary identifier into a safe single path segment."""
    cleaned = _UNSAFE_SEGMENT.sub("_", value.strip())
    cleaned = cleaned.strip("._-") or "unknown"
    return cleaned[:120]


def build_object_key(
    dataset_code: str,
    product_id: str,
    checksum_sha256: str,
    extension: str = "tif",
) -> str:
    """Build a deterministic, unique object key.

    The checksum is part of the key, so re-ingesting the same bytes produces
    the same key (idempotency) while different content never collides.
    """
    dataset_part = sanitise_key_part(dataset_code)
    product_part = sanitise_key_part(product_id)
    checksum_part = checksum_sha256.lower()[:16]
    extension_part = sanitise_key_part(extension).lstrip(".")
    return validate_object_key(f"{dataset_part}/{product_part}/{checksum_part}.{extension_part}")


def sha256_bytes(data: bytes) -> str:
    """Return the hex SHA-256 digest of `data`."""
    return hashlib.sha256(data).hexdigest()


class StorageBackend(ABC):
    """Object-storage-compatible contract for raster objects."""

    #: Short identifier recorded on every `raster_assets` row.
    name: str = "abstract"

    @abstractmethod
    def put_bytes(
        self, key: str, data: bytes, *, metadata: dict[str, Any] | None = None
    ) -> StoredObject:
        """Store `data` under `key`, replacing any previous object."""

    @abstractmethod
    def get_bytes(self, key: str, *, verify: bool = True) -> bytes:
        """Return the stored bytes; verifies the checksum by default."""

    @abstractmethod
    def head(self, key: str) -> StoredObject:
        """Return metadata for `key` without transferring its bytes."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True when `key` exists."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete `key`; deleting a missing object is not an error."""

    @abstractmethod
    def open(self, key: str) -> BinaryIO:
        """Open `key` for streaming reads."""

    def verify(self, key: str) -> StoredObject:
        """Recompute the checksum of a stored object and compare it."""
        raise NotImplementedError
