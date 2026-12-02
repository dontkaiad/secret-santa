"""Application factory.

Run with:  uvicorn app.main:create_app --factory
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import db, errors
from app.admin_alerts import TICK_SECONDS as ADMIN_TICK_SECONDS, admin_tick
from app.alerts import Alerts, ErrorBurst, missing_required_env
from app.auth import load_adapter
from app.auth.base import AuthAdapter
from app.config import ConfigError, Settings, load_settings, warn_about_settings
from app.notify import BotApiSender, Notifier
from app.reminders import TICK_SECONDS, reminder_tick
from app.routes import admin, public
from app.static import CSP, mount_frontend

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
    notifier: Optional[Notifier] = None,
    reminder_interval: float = TICK_SECONDS,
    admin_interval: float = ADMIN_TICK_SECONDS,
    alerts: Optional[Alerts] = None,
) -> FastAPI:
    """Build the app. Run it with ONE worker process: the reminder loop lives in
    the process, and several workers would each run it."""
    alerts = alerts if alerts is not None else Alerts.from_env()
    try:
        settings = settings or load_settings()
    except Exception as exc:                  # a malformed value: say so, then fail
        alerts.startup_failed("настройки", type(exc).__name__, missing_required_env())
        if isinstance(exc, ConfigError):      # a plain refusal with the reason, no traceback
            sys.exit(f"Santa did not start: {exc}")
        raise
    warn_about_settings(settings, logger)
    if settings.profiles_lock_at is None and not settings.allow_dev_auth:
        alerts.lock_not_set()
    if (os.environ.get("WEB_CONCURRENCY") or "1").strip() not in ("", "1"):
        logger.warning("WEB_CONCURRENCY > 1: run a single worker, or reminders will be duplicated.")

    connect = connect or (lambda: db.connect(settings.database_url))
    try:
        adapter = adapter or load_adapter(settings)
    except Exception as exc:
        alerts.startup_failed("адаптер входа", type(exc).__name__, missing_required_env())
        raise
    now = now or (lambda: datetime.now(timezone.utc))
    if notifier is None and settings.notify_bot_token:
        notifier = Notifier(BotApiSender(settings.notify_bot_token), connect, settings, alerts=alerts)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = None
        if notifier is not None and settings.profiles_lock_at is not None:
            task = asyncio.create_task(_reminder_loop(reminder_interval))
        app.state.reminder_task = task
        burst_task = asyncio.create_task(_burst_loop()) if alerts.enabled else None
        admin_task = asyncio.create_task(_admin_loop(admin_interval)) if alerts.enabled else None
        app.state.admin_alerts_task = admin_task
        yield
        for t in (task, burst_task, admin_task):
            if t is not None:
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await t

    burst = ErrorBurst(alerts)

    async def _burst_loop() -> None:
        """Once a minute: the 5xx burst says "recovered" after BURST_QUIET without an error."""
        while True:
            await asyncio.sleep(60)
            burst.tick()

    async def _reminder_loop(interval: float) -> None:
        while True:
            try:
                await asyncio.to_thread(reminder_tick, settings, adapter, connect, notifier, now())
            except Exception as exc:  # keep the loop alive; never log the message
                logger.warning("reminder tick failed (%s)", type(exc).__name__)
                alerts.task_failed("reminder_tick", type(exc).__name__)
            await asyncio.sleep(interval)

    async def _admin_loop(interval: float) -> None:
        """The organizer's progress messages (app/admin_alerts.py). Same guard as the reminders."""
        while True:
            try:
                await asyncio.to_thread(admin_tick, settings, adapter, connect, alerts, now())
            except Exception as exc:  # keep the loop alive; never log the message
                logger.warning("organizer alerts tick failed (%s)", type(exc).__name__)
                alerts.task_failed("admin_tick", type(exc).__name__)
            await asyncio.sleep(interval)

    app = FastAPI(title="secret-santa", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings = settings
    app.state.adapter = adapter
    app.state.connect = connect
    app.state.now = now
    app.state.notifier = notifier
    app.state.alerts = alerts
    app.state.reminder_task = None
    app.state.admin_alerts_task = None
    errors.install(app)

    allowed_origin = _origin_of(settings.site_url)

    def route_of(request: Request) -> str:
        """`POST /api/admin/participants/{pid}`: the method and the route TEMPLATE. Never the real
        path: it can carry ids and tokens."""
        route = request.scope.get("route")
        return f"{request.method} {getattr(route, 'path', None) or '(unmatched)'}"

    async def answer(request: Request, call_next):
        """call_next, counting server errors (raised or returned) for the 5xx alert."""
        try:
            response = await call_next(request)
        except Exception:
            burst.record(route_of(request), 500)
            raise
        if response.status_code >= 500:
            burst.record(route_of(request), response.status_code)
        return response

    @app.middleware("http")
    async def api_guard(request: Request, call_next):
        """CSRF defence and caching rules for /api.

        The session cookie is shared across sibling subdomains, so another site
        under the same parent domain could make the browser send it. State
        changes therefore need an exact Origin match and a JSON body (which a
        plain cross-site form cannot produce).
        """
        if not request.url.path.startswith("/api/"):
            response = await answer(request, call_next)
            response.headers["Content-Security-Policy"] = CSP
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "same-origin"
            return response
        if request.method not in _SAFE_METHODS:
            if allowed_origin:
                if (request.headers.get("origin") or "").lower().rstrip("/") != allowed_origin:
                    return _reject(403, "bad_origin")
            elif not settings.allow_dev_auth:
                return _reject(403, "origin_not_configured")
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return _reject(415, "unsupported_media_type")
        response = await answer(request, call_next)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(public.router)
    app.include_router(admin.router)
    mount_frontend(app, settings.static_dir)    # last: its catch-all must not shadow the routes above
    return app
