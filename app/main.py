"""Application factory.

Run with:  uvicorn app.main:create_app --factory
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import db, errors
from app.auth import load_adapter
from app.auth.base import AuthAdapter
from app.config import Settings, load_settings, warn_about_settings
from app.routes import admin, public

logger = logging.getLogger("secret_santa")

_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _origin_of(url: str) -> str:
    parts = urlsplit(url or "")
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else ""


def _reject(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers={"Cache-Control": "no-store"})


def create_app(
    settings: Optional[Settings] = None,
    adapter: Optional[AuthAdapter] = None,
    connect: Optional[Callable[[], psycopg.Connection]] = None,
    now: Optional[Callable[[], datetime]] = None,
) -> FastAPI:
    settings = settings or load_settings()
    warn_about_settings(settings, logger)

    app = FastAPI(title="secret-santa", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.adapter = adapter or load_adapter(settings)
    app.state.connect = connect or (lambda: db.connect(settings.database_url))
    app.state.now = now or (lambda: datetime.now(timezone.utc))
    errors.install(app)

    allowed_origin = _origin_of(settings.site_url)

    @app.middleware("http")
    async def api_guard(request: Request, call_next):
        """CSRF defence and caching rules for /api.

        The session cookie is shared across sibling subdomains, so another site
        under the same parent domain could make the browser send it. State
        changes therefore need an exact Origin match and a JSON body (which a
        plain cross-site form cannot produce).
        """
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        if request.method not in _SAFE_METHODS:
            if allowed_origin:
                if (request.headers.get("origin") or "").lower().rstrip("/") != allowed_origin:
                    return _reject(403, "bad_origin")
            elif not settings.allow_dev_auth:
                return _reject(403, "origin_not_configured")
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return _reject(415, "unsupported_media_type")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(public.router)
    app.include_router(admin.router)
    return app
