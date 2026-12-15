"""Pagination envelope shared by the service and API layers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


@dataclass(frozen=True)
class Page[T]:
    """One page of results."""

    items: Sequence[T]
    total: int
    limit: int
    offset: int

    @property
    def has_more(self) -> bool:
        """True when more items exist behind this page."""
        return self.offset + len(self.items) < self.total


def clamp_limit(limit: int | None, *, default: int = DEFAULT_LIMIT) -> int:
    """Clamp a requested page size into the allowed range."""
    if limit is None:
        return default
    return max(1, min(int(limit), MAX_LIMIT))


def clamp_offset(offset: int | None) -> int:
    """Clamp a requested offset to a non-negative value."""
    if offset is None:
        return 0
    return max(0, int(offset))
