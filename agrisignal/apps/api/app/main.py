"""AgriSignal API entrypoint.

Application factory so tests and tooling can build configured instances. All
routes are versioned under the configured prefix (default `/api/v1`).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.error_handlers import install_error_handlers
from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()
    logger.info(
        "api.startup",
        app=settings.app_name,
        version=settings.version,
        env=settings.env,
    )
    try:
        yield
    finally:
        from app.core.db import dispose_engine

        dispose_engine()
        logger.info("api.shutdown")


def create_app() -> FastAPI:
    """Build the FastAPI application from current settings."""
    settings = get_settings()
    expose_docs = not settings.is_production

    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    install_error_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
