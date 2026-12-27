"""Shared response envelopes."""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):  # noqa: UP046 - Pydantic v2 generic compatibility
    """One page of results using a stable limit/offset envelope."""

    model_config = ConfigDict(from_attributes=True)

    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorBody(BaseModel):
    """Machine-readable and human-readable error context."""

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """The single error envelope returned by the API."""

    error: ErrorBody
