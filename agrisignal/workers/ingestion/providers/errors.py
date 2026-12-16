"""Provider error taxonomy and retry classification.

Every provider failure is mapped onto one of three dispositions so the queue
can decide whether to retry:

* `TRANSIENT` — retry with backoff (timeouts, connection errors, HTTP 429 and
  5xx). The provider may succeed later.
* `PERMANENT` — do not retry (a malformed request, an unsupported parameter,
  an unparsable response). Retrying cannot change the outcome.
* `AUTHENTICATION` — do not retry automatically; the operator must fix the
  credentials.
"""

from __future__ import annotations

from enum import StrEnum


class ProviderError(RuntimeError):
    """Base class for every provider failure."""


class ProviderConfigurationError(ProviderError):
    """The provider is not configured correctly (missing URL, bad parameter)."""


class ProviderAuthenticationError(ProviderError):
    """The provider rejected the credentials (HTTP 400/401/403).

    Retrying cannot fix a wrong or missing key, so the caller must not retry
    automatically; an operator has to supply valid credentials.
    """


class ProviderRequestError(ProviderError):
    """The request could not be completed (network or HTTP failure)."""


class ProviderTimeoutError(ProviderRequestError):
    """The provider did not answer within the configured timeout."""


class ProviderRateLimitedError(ProviderRequestError):
    """The provider asked us to slow down (HTTP 429)."""


class ProviderUnavailableError(ProviderRequestError):
    """The provider answered with a server-side failure (HTTP 5xx)."""


class ProviderResponseError(ProviderError):
    """The provider answered, but the payload could not be understood."""


class ErrorDisposition(StrEnum):
    """How the caller should treat a failure."""

    TRANSIENT = "transient"
    PERMANENT = "permanent"
    AUTHENTICATION = "authentication"


def classify_error(exc: BaseException) -> ErrorDisposition:
    """Classify an exception for retry purposes."""
    if isinstance(exc, ProviderTimeoutError | ProviderRateLimitedError):
        return ErrorDisposition.TRANSIENT
    if isinstance(exc, ProviderUnavailableError):
        return ErrorDisposition.TRANSIENT
    if isinstance(exc, ProviderRequestError):
        return ErrorDisposition.TRANSIENT
    if isinstance(exc, ProviderConfigurationError):
        return ErrorDisposition.AUTHENTICATION
    if isinstance(exc, ProviderAuthenticationError):
        return ErrorDisposition.AUTHENTICATION
    if isinstance(exc, ProviderResponseError):
        return ErrorDisposition.PERMANENT
    return ErrorDisposition.PERMANENT
