"""In-memory fixed-window rate limiting for sensitive endpoints.

A single process counts attempts per key (client address + endpoint scope) in
one-minute windows. The store is deliberately in memory: the API is a modular
monolith (ADR-010) and auth endpoints only need protection from a single
source hammering them. Behind a proxy the client address is the proxy, so
deployments that need per-user limits must put a shared store behind this
interface — see docs/SECURITY.md.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

#: Window length for every "per minute" limit.
WINDOW_SECONDS = 60.0

#: Bound on remembered keys; expired entries are pruned before this is hit.
MAX_TRACKED_KEYS = 10_000


@dataclass
class RateLimiter:
    """Fixed-window counter: `hit` returns False once `limit` is exceeded."""

    _windows: dict[str, tuple[float, int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def hit(self, key: str, *, limit: int, now: float | None = None) -> bool:
        """Count one attempt for `key`; False when the window is exhausted.

        `now` exists for tests that need to move time without sleeping.
        """
        if now is None:
            now = time.monotonic()
        with self._lock:
            window_start, count = self._windows.get(key, (now, 0))
            if now - window_start >= WINDOW_SECONDS:
                window_start, count = now, 0
            count += 1
            if len(self._windows) >= MAX_TRACKED_KEYS and key not in self._windows:
                self._prune(now)
            self._windows[key] = (window_start, count)
            return count <= limit

    def reset(self) -> None:
        """Forget every counter (tests and manual administration)."""
        with self._lock:
            self._windows.clear()

    def _prune(self, now: float) -> None:
        """Drop expired windows so memory stays bounded."""
        for key in [
            key
            for key, (start, _) in self._windows.items()
            if now - start >= WINDOW_SECONDS
        ]:
            del self._windows[key]


_default_limiter = RateLimiter()


def default_limiter() -> RateLimiter:
    """Return the process-wide limiter used by the API dependencies."""
    return _default_limiter


def reset_default_limiter() -> None:
    """Clear the process-wide limiter (used by test fixtures)."""
    _default_limiter.reset()
