"""HTTP error-envelope handlers for expected service and validation failures."""

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

from app.core.errors import ServiceError
from app.core.logging import get_logger

logger = get_logger(__name__)


def _error_payload(
    *,
    code: str,
    message: str,
    details: dict,
) -> dict[str, dict]:
    """Build the single error envelope used by the API."""
    return {"error": {"code": code, "message": message, "details": details}}


def install_error_handlers(app: FastAPI) -> None:
    """Install the service-error and request-validation handlers on ``app``."""

    @app.exception_handler(ServiceError)
    def handle_service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    def handle_request_validation(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                code="validation_error",
                message="Request validation failed",
                details={"errors": jsonable_encoder(exc.errors())},
            ),
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    def handle_database_unavailable(
        _request: Request,
        exc: OperationalError | InterfaceError,
    ) -> JSONResponse:
        """A dead database is an outage, not a client error: answer 503.

        Without this handler the driver's exception escapes as a bare
        `500 Internal Server Error` with no envelope, which breaks the
        contract in docs/API.md §3.
        """
        logger.error(
            "database.unavailable",
            error_type=type(exc).__name__,
            message=str(exc.orig) if exc.orig is not None else str(exc),
        )
        return JSONResponse(
            status_code=503,
            content=_error_payload(
                code="service_unavailable",
                message="The database is unavailable; please try again shortly.",
                details={},
            ),
        )
