"""Request dependencies: who is calling, are they an admin, a DB connection."""
from __future__ import annotations

from datetime import datetime
from typing import Iterator

import psycopg
from fastapi import Depends, Request

from app.config import Settings
from app.errors import ApiError


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_now(request: Request) -> datetime:
    return request.app.state.now()


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """One connection per request: committed if the handler succeeds, else rolled back."""
    conn = request.app.state.connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def current_user(request: Request) -> int:
    """The caller's tg_id. 401 without a session, 403 without access."""
    adapter = request.app.state.adapter
    tg_id = adapter.get_tg_id(request)
    if tg_id is None:
        raise ApiError(401, "unauthorized", login_url=request.app.state.settings.login_url)
    if not adapter.has_access(tg_id):
        raise ApiError(403, "no_access")
    return tg_id


def current_admin(tg_id: int = Depends(current_user),
                  settings: Settings = Depends(get_settings)) -> int:
    if tg_id not in settings.admin_tg_ids:
        raise ApiError(403, "not_admin")
    return tg_id
