"""Default adapter: shared signed-cookie SSO plus a `grants` table.

* Identity: a signed `hl_session` cookie (itsdangerous, shared SESSION_SECRET)
  that carries {"tg_id": <int>}, set by a separate login service.
* Access: an approved row in `grants (tg_id, app, status)` for AUTH_APP_NAME,
  in a separate auth database (AUTH_DATABASE_URL). Read-only.
* Names: a `people (tg_id, display_name)` table in the same database. The table must exist
  (the queries read it); a person without a row simply has no name.
"""
from __future__ import annotations

from typing import List, Optional

import psycopg
from itsdangerous import URLSafeTimedSerializer
from psycopg.rows import dict_row

from app.auth.base import Participant
from app.config import Settings

SESSION_COOKIE = "hl_session"
_SESSION_SALT = "heylark.session"
SESSION_MAX_AGE_SECONDS = 30 * 24 * 3600


def read_session(token: Optional[str], secret: str,
                 max_age: int = SESSION_MAX_AGE_SECONDS) -> Optional[int]:
    """tg_id from a session token, or None for missing/forged/expired ones."""
    if not token or not secret:
        return None
    try:
        payload = URLSafeTimedSerializer(secret, salt=_SESSION_SALT).loads(token, max_age=max_age)
    except Exception:
        return None
    tg_id = payload.get("tg_id") if isinstance(payload, dict) else None
    return tg_id if isinstance(tg_id, int) and not isinstance(tg_id, bool) else None


class HeylarkAdapter:
    def __init__(self, settings: Settings):
        if not settings.session_secret:
            raise RuntimeError("SESSION_SECRET is required for the heylark adapter")
        if not settings.auth_database_url or not settings.auth_app_name:
            raise RuntimeError("AUTH_DATABASE_URL and AUTH_APP_NAME are required")
        self._secret = settings.session_secret
        self._dsn = settings.auth_database_url
        self._app = settings.auth_app_name

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def get_tg_id(self, request) -> Optional[int]:
        return read_session(request.cookies.get(SESSION_COOKIE), self._secret)

    def has_access(self, tg_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM grants WHERE tg_id = %s AND app = %s AND status = 'approved'",
                (tg_id, self._app),
            ).fetchone()
        return row is not None

    def get_display_name(self, tg_id: int) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT display_name FROM people WHERE tg_id = %s", (tg_id,)
            ).fetchone()
        return (row["display_name"] or None) if row else None

    def list_participants(self) -> List[Participant]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT g.tg_id, p.display_name FROM grants g "
                "LEFT JOIN people p ON p.tg_id = g.tg_id "
                "WHERE g.app = %s AND g.status = 'approved' ORDER BY g.tg_id",
                (self._app,),
            ).fetchall()
        return [Participant(tg_id=r["tg_id"], name=r["display_name"] or None) for r in rows]
