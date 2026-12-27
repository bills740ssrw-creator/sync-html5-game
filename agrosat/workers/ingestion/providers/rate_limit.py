"""Client-side rate limiting for provider calls.

NASA POWER publishes no numeric quota but states that excessive synchronous
requests may be blocked, and that requests finer than ~0.5 degrees repeat the
same information. The limiter enforces a minimum interval between calls so a
batch ingestion run stays a good citizen.
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """Allow at most `requests_per_second` calls, evenly spaced."""

    def __init__(self, requests_per_second: float) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self._min_interval = 1.0 / requests_per_second
        self._last_call = 0.0
        self._lock = threading.Lock()

    @property
    def min_interval(self) -> float:
        """Minimum number of seconds between two calls."""
        return self._min_interval

    def wait(self) -> float:
        """Block until the next call may be made; returns the seconds waited."""
        with self._lock:
            now = time.monotonic()
            earliest = self._last_call + self._min_interval
            sleep_for = max(0.0, earliest - now)
            if sleep_for:
                time.sleep(sleep_for)
                now = time.monotonic()
            self._last_call = now
        return sleep_for
