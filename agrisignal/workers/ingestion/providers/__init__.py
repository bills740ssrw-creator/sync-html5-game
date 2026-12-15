"""Provider adapters (ADR-003).

Every external data source is reached through an adapter in this package.
Nothing outside `ingestion` may know a vendor's API shape, and scientific code
never performs I/O.

Only NASA POWER is implemented so far. The other planned providers (FIRMS,
GIBS, Sentinel-2, SMAP) are **not** stubbed: there are no fake adapters.
"""

from ingestion.providers.base import (
    BaseProvider,
    ObservationValue,
    Provenance,
    ProviderCoverage,
    ProviderDataset,
    ProviderResult,
)
from ingestion.providers.errors import (
    ErrorDisposition,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitedError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    classify_error,
)

__all__ = [
    "BaseProvider",
    "ErrorDisposition",
    "ObservationValue",
    "ProviderConfigurationError",
    "ProviderCoverage",
    "ProviderDataset",
    "ProviderError",
    "ProviderRateLimitedError",
    "ProviderRequestError",
    "ProviderResponseError",
    "ProviderResult",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "Provenance",
    "classify_error",
]
