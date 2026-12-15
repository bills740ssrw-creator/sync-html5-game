"""Filesystem response cache for provider calls.

NASA POWER asks users not to submit many synchronous requests and warns that
applications repeatedly asking for the same location may be blocked. A local
cache keeps repeated ingestion runs (and API retries) from hitting the service
again.

The cache is keyed by the full request (method + URL + sorted query
parameters) and stores the raw response body together with the time it was
retrieved, so a cached payload never masquerades as a fresh one.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CacheEntry:
    """One cached response."""

    key: str
    body: bytes
    stored_at: float
    url: str
    metadata: dict[str, Any]


class ResponseCache:
    """A small, thread-safe-enough, filesystem-backed response cache."""

    def __init__(self, directory: Path | str, ttl_seconds: int = 3600) -> None:
        self._directory = Path(directory).expanduser()
        self._ttl_seconds = ttl_seconds
        self._directory.mkdir(parents=True, exist_ok=True)

    @property
    def directory(self) -> Path:
        """Directory holding the cached payloads."""
        return self._directory

    @staticmethod
    def make_key(url: str, params: dict[str, Any] | None = None) -> str:
        """Build a stable cache key for a request."""
        canonical = json.dumps(
            {"url": url, "params": dict(sorted((params or {}).items()))},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _path_for(self, key: str) -> Path:
        return self._directory / f"{key}.json"

    def get(self, url: str, params: dict[str, Any] | None = None) -> CacheEntry | None:
        """Return a fresh cache entry, or None when absent or expired."""
        key = self.make_key(url, params)
        path = self._path_for(key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        stored_at = float(payload.get("stored_at", 0.0))
        if self._ttl_seconds >= 0 and (time.time() - stored_at) > self._ttl_seconds:
            return None
        body = str(payload.get("body", "")).encode("utf-8")
        return CacheEntry(
            key=key,
            body=body,
            stored_at=stored_at,
            url=str(payload.get("url", url)),
            metadata=dict(payload.get("metadata", {})),
        )

    def set(
        self,
        url: str,
        params: dict[str, Any] | None,
        body: bytes,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> CacheEntry:
        """Store a response body in the cache."""
        key = self.make_key(url, params)
        stored_at = time.time()
        path = self._path_for(key)
        payload = {
            "key": key,
            "url": url,
            "params": dict(sorted((params or {}).items())),
            "stored_at": stored_at,
            "body": body.decode("utf-8"),
            "metadata": metadata or {},
        }
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return CacheEntry(
            key=key,
            body=body,
            stored_at=stored_at,
            url=url,
            metadata=metadata or {},
        )

    def clear_expired(self) -> int:
        """Delete expired entries; returns the number of files removed."""
        removed = 0
        now = time.time()
        for path in self._directory.glob("*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                stored_at = float(payload.get("stored_at", 0.0))
            except (OSError, json.JSONDecodeError):
                path.unlink(missing_ok=True)
                removed += 1
                continue
            if self._ttl_seconds >= 0 and (now - stored_at) > self._ttl_seconds:
                path.unlink(missing_ok=True)
                removed += 1
        return removed
