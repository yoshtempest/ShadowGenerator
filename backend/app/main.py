"""Ponto de entrada FastAPI do ShadowGenerator."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_chat, routes_generations, routes_images, routes_system, ws
from app.config import Settings, get_settings
from app.engine.base import Engine
from app.exceptions import (
    AssetNotInstalledError,
    ConflictError,
    EngineUnavailableError,
    InvalidParameterError,
    ModelNotInstalledError,
    NotFoundError,
    ShadowError,
    UnknownAssetError,
    UnknownModelError,
    UnsupportedModelError,
)
from app.services.tempest_search import TempestNotConfiguredError, TempestSearchError
from app.state import AppState

logger = logging.getLogger(__name__)


def _status_for(exc: ShadowError) -> int:
    if isinstance(exc, NotFoundError):
        return 404
    if isinstance(exc, ConflictError):
        return 409
    if isinstance(
        exc, (ModelNotInstalledError, EngineUnavailableError, TempestNotConfiguredError)
    ):
        return 503
    if isinstance(exc, TempestSearchError):
        return 502
    if isinstance(
        exc,
        (
            InvalidParameterError,
            UnknownModelError,
            UnsupportedModelError,
            UnknownAssetError,
            AssetNotInstalledError,
        ),
    ):
        return 422
    return 400


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    tempest: Any | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    container = AppState(settings, engine=engine, tempest=tempest)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        await app.state.container.start()
        try:
            yield
        finally:
            await app.state.container.stop()

    app = FastAPI(
        title=settings.app_name,
        description="API local para geração de imagens com ComfyUI e Stable Diffusion.",
        version=settings.version,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.container = container

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(ShadowError)
    async def handle_shadow_error(_request: Request, exc: ShadowError) -> JSONResponse:
        return JSONResponse(status_code=_status_for(exc), content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        messages: list[str] = []
        for error in exc.errors():
            location = ".".join(
                str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")
            )
            message = str(error.get("msg", "Valor inválido."))
            if message.startswith("Value error, "):
                message = message[len("Value error, ") :]
            messages.append(f"{location}: {message}" if location else message)
        detail = "; ".join(messages) or "Dados inválidos."
        return JSONResponse(status_code=422, content={"detail": detail})

    app.include_router(routes_system.root_router)
    app.include_router(routes_system.router)
    app.include_router(routes_generations.router)
    app.include_router(routes_images.router)
    app.include_router(routes_chat.router)
    app.include_router(ws.router)

    static_dir = settings.static_dir
    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
    else:
        logger.info(
            "Frontend compilado não encontrado em %s; use o Vite em modo dev "
            "ou rode `npm run build`.",
            static_dir,
        )
    return app


app = create_app()
