"""Organizer audit log with a hard whitelist on what may be recorded.

`detail` can hold only card field names or a count, never card contents and
never anything about who got whom. The check is code, not convention: an entry
that does not match is rejected before it reaches the database.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import psycopg

from app.cards import CARD_FIELDS

ACTIONS = ("draw", "draw_force", "reset", "edit_profile")
COUNT_KEYS = ("incomplete",)

_FIELD = "|".join(CARD_FIELDS)
_KEYS = "|".join(COUNT_KEYS)
_DETAIL = re.compile(rf"(?:|(?:{_KEYS})=\d+|(?:{_FIELD})(?:,(?:{_FIELD}))*)")


def fields_detail(fields: Iterable[str]) -> str:
    return ",".join(fields)


def count_detail(key: str, count: int) -> str:
    return f"{key}={int(count)}"


def is_allowed(action: str, detail: str) -> bool:
    return action in ACTIONS and _DETAIL.fullmatch(detail) is not None


def record(conn: psycopg.Connection, admin_tg_id: int, action: str, *,
           target_tg_id: Optional[int] = None, detail: str = "") -> None:
    if not is_allowed(action, detail):
        raise ValueError("audit entry rejected")  # deliberately no content in the message
    conn.execute(
        "INSERT INTO admin_audit (admin_tg_id, action, target_tg_id, detail) "
        "VALUES (%s, %s, %s, %s)",
        (admin_tg_id, action, target_tg_id, detail),
    )
