"""Raster object storage abstraction (ADR-0008).

The platform stores raster *objects* (COG files) outside PostgreSQL. This
package defines the storage contract and one production-ready implementation:

* `StorageBackend` — the interface every backend implements. It is
  object-storage compatible: put/get/head/delete plus integrity checks.
* `LocalFileSystemStorage` — the development backend, used by tests and local
  runs. The same interface is implemented by an S3-compatible backend when a
  deployment needs it; no ingestion or science code may depend on which one is
  in use.

PostgreSQL stores only metadata about these objects (ADR-0008), never their
bytes.
"""

from raster_storage.base import (
    IntegrityError,
    InvalidObjectKey,
    ObjectNotFound,
    StorageBackend,
    StorageError,
    StoredObject,
    build_object_key,
    sha256_bytes,
    validate_object_key,
)
from raster_storage.local import LocalFileSystemStorage

__all__ = [
    "IntegrityError",
    "InvalidObjectKey",
    "LocalFileSystemStorage",
    "ObjectNotFound",
    "StorageBackend",
    "StorageError",
    "StoredObject",
    "build_object_key",
    "sha256_bytes",
    "validate_object_key",
]
