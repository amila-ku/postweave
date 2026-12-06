"""FastAPI app factory.

Wires module routers, global exception handlers, CORS, and OTel
instrumentation. Concrete adapter wiring lives in each module's
`frameworks/dependencies.py` and is referenced via `Depends()`.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from core.config import settings
from core.db import dispose_engine
from core.exceptions import DomainError, RateLimitError
from core.redis_client import close_redis
from core.telemetry import get_logger, init_telemetry

logger = get_logger(__name__)


def _problem(payload: dict[str, Any], status_code: int) -> JSONResponse:
    headers = {}
    if (retry_after := payload.get("retry_after")) is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(content=payload, status_code=status_code, headers=headers)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup/shutdown: init OTel, dispose engine + Redis at end."""
    init_telemetry(app)
    logger.info("api.startup", environment=settings.environment)
    try:
        yield
    finally:
        await dispose_engine()
        await close_redis()
        logger.info("api.shutdown")


def create_app() -> FastAPI:
    """Build the configured FastAPI application."""
    app = FastAPI(
        title="Postweave API",
        version="0.1.0",
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
        swagger_ui_parameters={
            # Keep the Bearer token alive across page refreshes — essential for JWT testing
            "persistAuthorization": True,
            # Show how long each request took
            "displayRequestDuration": True,
            # Search box above the endpoint list
            "filter": True,
            # Show endpoints collapsed by tag, not fully expanded
            "docExpansion": "list",
            # Auto-enable "Try it out" so you don't click it every time
            "tryItOutEnabled": True,
            # Readable dark theme for response bodies
            "syntaxHighlight": {"theme": "obsidian"},
        },
    )

    # ---- CORS ---------------------------------------------------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )

    # ---- Request-id middleware ---------------------------------------------
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    # ---- Exception handlers (ProblemDetail) --------------------------------
    @app.exception_handler(DomainError)
    async def _domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return _problem(exc.to_problem_detail(), exc.status_code)

    @app.exception_handler(RateLimitError)
    async def _rate_limit_handler(_: Request, exc: RateLimitError) -> JSONResponse:
        payload = exc.to_problem_detail()
        return _problem(payload, exc.status_code)

    @app.exception_handler(PydanticValidationError)
    async def _pydantic_handler(_: Request, exc: PydanticValidationError) -> JSONResponse:
        return _problem(
            {
                "type": "https://postweave.dev/errors/validation",
                "title": "Validation failed",
                "status": 422,
                "errors": exc.errors(),
            },
            422,
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("api.unhandled_exception", error=str(exc))
        return _problem(
            {
                "type": "about:blank",
                "title": "Internal server error",
                "status": 500,
                "detail": "An unexpected error occurred.",
            },
            500,
        )

    # ---- Health endpoint ----------------------------------------------------
    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "env": settings.environment}

    # ---- Module routers (registered here — keep imports lazy to avoid
    # initialising every module's deps at import time) ------------------------
    from modules.auth.frameworks.router import router as auth_router
    from modules.channels.shared.frameworks.router import router as channels_router
    from modules.compose.frameworks.router import router as compose_router
    from modules.media.frameworks.router import router as media_router
    from modules.posts.frameworks.router import router as posts_router
    from modules.workspaces.frameworks.router import router as workspaces_router

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(workspaces_router, prefix="/api/v1")
    app.include_router(channels_router, prefix="/api/v1")
    app.include_router(posts_router, prefix="/api/v1")
    app.include_router(media_router, prefix="/api/v1")
    app.include_router(compose_router, prefix="/api/v1")

    return app


app = create_app()
