"""Provider contract shared by every external data adapter.

A provider adapter is responsible for:

* configuration/authentication (nothing secret is stored here — POWER needs no
  key, future providers read credentials from the environment),
* dataset discovery,
* coverage discovery,
* data retrieval,
* response validation,
* provenance generation,
* rate-limit handling, retries and error classification.

The base class implements the HTTP concerns (cache, rate limit, retry with
exponential backoff, error classification); subclasses implement the vendor
specific parts.
"""

from __future__ import annotations

import json
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, ClassVar

import httpx

from ingestion.providers.cache import ResponseCache
from ingestion.providers.errors import (
    ErrorDisposition,
    ProviderRateLimitedError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    classify_error,
)
from ingestion.providers.rate_limit import RateLimiter


@dataclass(frozen=True)
class ProviderDataset:
    """A dataset an adapter can deliver."""

    provider: str
    code: str
    name: str
    description: str
    temporal_resolution: str
    spatial_resolution: str | None
    units: Mapping[str, str]
    parameters: tuple[str, ...]
    documentation_url: str
    license_information: str
    attribution: str


@dataclass(frozen=True)
class ObservationValue:
    """One value (or one explicit absence) delivered by a provider."""

    variable: str
    value: float | None
    unit: str | None
    native_unit: str | None
    observed_at: datetime
    period_end: datetime | None
    observation_type: str
    quality_flags: Mapping[str, Any] = field(default_factory=dict)
    missing_data_reason: str | None = None


@dataclass(frozen=True)
class Provenance:
    """Everything needed to trace a value back to its source."""

    provider: str
    dataset_code: str
    landing_page: str
    documentation_url: str
    license_information: str
    attribution: str
    request_url: str
    retrieved_at: datetime
    collection: str | None = None
    source_timestamp: datetime | None = None
    native_units: Mapping[str, str] = field(default_factory=dict)
    extra: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Serialise for storage in `observations.provenance`."""
        return {
            "provider": self.provider,
            "dataset_code": self.dataset_code,
            "collection": self.collection,
            "landing_page": self.landing_page,
            "documentation_url": self.documentation_url,
            "license_information": self.license_information,
            "attribution": self.attribution,
            "request_url": self.request_url,
            "retrieved_at": self.retrieved_at.isoformat(),
            "source_timestamp": (
                self.source_timestamp.isoformat() if self.source_timestamp else None
            ),
            "native_units": dict(self.native_units),
            **dict(self.extra),
        }


@dataclass(frozen=True)
class ProviderCoverage:
    """What the provider says it covers."""

    dataset_code: str
    temporal_resolution: str
    start_at: datetime | None = None
    end_at: datetime | None = None
    spatial_resolution: str | None = None
    sources: tuple[str, ...] = ()
    status: str = "available"
    notes: str | None = None


@dataclass
class ProviderResult:
    """The outcome of one provider call."""

    observations: list[ObservationValue]
    provenance: Provenance
    coverage: ProviderCoverage
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FetchMetadata:
    """How a payload was obtained (fresh, cached, how many attempts)."""

    request_url: str
    retrieved_at: datetime
    from_cache: bool
    attempts: int
    status_code: int | None = None


class BaseProvider(ABC):
    """Base class for provider adapters."""

    provider_name: ClassVar[str] = "abstract"

    def __init__(
        self,
        *,
        client: httpx.Client,
        cache: ResponseCache,
        rate_limiter: RateLimiter,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        random_source: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self._cache = cache
        self._rate_limiter = rate_limiter
        self._max_retries = max(1, max_retries)
        self._backoff_base = backoff_base_seconds
        self._sleep = sleep
        self._random = random_source

    # --- contract ------------------------------------------------------------

    @abstractmethod
    def list_datasets(self) -> list[ProviderDataset]:
        """Return the datasets this adapter can deliver."""

    @abstractmethod
    def discover_coverage(
        self,
        *,
        resolution: str = "daily",
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> ProviderCoverage:
        """Return what the provider covers for the given request."""

    @abstractmethod
    def fetch_observations(
        self,
        *,
        resolution: str = "daily",
        latitude: float,
        longitude: float,
        parameters: Sequence[str],
        start_date: date | None = None,
        end_date: date | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
    ) -> ProviderResult:
        """Retrieve observations with full provenance and coverage."""

    # --- shared HTTP behaviour ----------------------------------------------

    def _backoff_delay(self, attempt: int, retry_after: float | None = None) -> float:
        """Exponential backoff with jitter; honours `Retry-After` when present."""
        if retry_after is not None:
            return retry_after
        exponential = self._backoff_base * (2 ** (attempt - 1))
        return exponential * (0.5 + self._random() / 2)

    def _get_json(
        self, url: str, params: Mapping[str, Any] | None = None
    ) -> tuple[dict[str, Any], FetchMetadata]:
        """GET a JSON document with caching, rate limiting and retries.

        Returns the parsed payload and metadata describing how it was obtained.
        """
        params_dict = dict(params or {})
        cached = self._cache.get(url, params_dict)
        if cached is not None:
            payload = self._parse_json(cached.body, url)
            return payload, FetchMetadata(
                request_url=url,
                retrieved_at=datetime.fromtimestamp(cached.stored_at, tz=UTC),
                from_cache=True,
                attempts=0,
            )

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            self._rate_limiter.wait()
            retry_after: float | None = None
            try:
                response = self._client.get(url, params=params_dict)
            except httpx.TimeoutException as exc:
                last_error = ProviderTimeoutError(f"timeout requesting {url}: {exc}")
            except httpx.HTTPError as exc:
                last_error = ProviderRequestError(f"request to {url} failed: {exc}")
            else:
                status = response.status_code
                if status == 429:
                    last_error = ProviderRateLimitedError(
                        f"provider rate limited the request to {url}"
                    )
                    retry_after = self._parse_retry_after(response.headers.get("retry-after"))
                elif status >= 500:
                    last_error = ProviderUnavailableError(
                        f"provider returned HTTP {status} for {url}"
                    )
                elif status >= 400:
                    # A client error will not change on retry.
                    raise ProviderResponseError(
                        f"provider rejected the request to {url} with HTTP {status}: "
                        f"{response.text[:300]}"
                    )
                else:
                    body = response.content
                    self._cache.set(
                        url,
                        params_dict,
                        body,
                        metadata={"status_code": status, "provider": self.provider_name},
                    )
                    payload = self._parse_json(body, url)
                    return payload, FetchMetadata(
                        request_url=url,
                        retrieved_at=datetime.now(UTC),
                        from_cache=False,
                        attempts=attempt,
                        status_code=status,
                    )

            disposition = classify_error(last_error)
            if disposition is not ErrorDisposition.TRANSIENT:
                raise last_error
            if attempt < self._max_retries:
                self._sleep(self._backoff_delay(attempt, retry_after))

        assert last_error is not None
        raise last_error

    def _get_text(
        self,
        url: str,
        params: Mapping[str, Any] | None = None,
        *,
        cache_url: str | None = None,
    ) -> tuple[str, FetchMetadata]:
        """GET a non-JSON document with caching, rate limiting and retries.

        FIRMS answers with CSV, so the shared HTTP behaviour is reused for
        text payloads as well.

        ``cache_url`` overrides the URL used to key and to *store* the cache
        entry. Providers whose URL embeds a credential (FIRMS puts the MAP_KEY
        in the path) pass a redacted URL here so the secret never reaches the
        filesystem cache.
        """
        params_dict = dict(params or {})
        cache_key_url = cache_url or url
        cached = self._cache.get(cache_key_url, params_dict)
        if cached is not None:
            return cached.body.decode("utf-8", errors="replace"), FetchMetadata(
                request_url=url,
                retrieved_at=datetime.fromtimestamp(cached.stored_at, tz=UTC),
                from_cache=True,
                attempts=0,
            )

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            self._rate_limiter.wait()
            retry_after: float | None = None
            try:
                response = self._client.get(url, params=params_dict)
            except httpx.TimeoutException as exc:
                last_error = ProviderTimeoutError(f"timeout requesting {url}: {exc}")
            except httpx.HTTPError as exc:
                last_error = ProviderRequestError(f"request to {url} failed: {exc}")
            else:
                status = response.status_code
                if status == 429:
                    last_error = ProviderRateLimitedError(
                        f"provider rate limited the request to {url}"
                    )
                    retry_after = self._parse_retry_after(response.headers.get("retry-after"))
                elif status >= 500:
                    last_error = ProviderUnavailableError(
                        f"provider returned HTTP {status} for {url}"
                    )
                elif status >= 400:
                    # A client error will not change on retry.
                    raise ProviderResponseError(
                        f"provider rejected the request to {url} with HTTP {status}: "
                        f"{response.text[:300]}"
                    )
                else:
                    body = response.content
                    self._cache.set(
                        cache_key_url,
                        params_dict,
                        body,
                        metadata={"status_code": status, "provider": self.provider_name},
                    )
                    return body.decode("utf-8", errors="replace"), FetchMetadata(
                        request_url=url,
                        retrieved_at=datetime.now(UTC),
                        from_cache=False,
                        attempts=attempt,
                        status_code=status,
                    )

            disposition = classify_error(last_error)
            if disposition is not ErrorDisposition.TRANSIENT:
                raise last_error
            if attempt < self._max_retries:
                self._sleep(self._backoff_delay(attempt, retry_after))

        assert last_error is not None
        raise last_error

    @staticmethod
    def _parse_json(body: bytes, url: str) -> dict[str, Any]:
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise ProviderResponseError(f"provider returned invalid JSON for {url}") from exc
        if not isinstance(payload, dict):
            raise ProviderResponseError(f"provider returned an unexpected payload for {url}")
        return payload

    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            return None
