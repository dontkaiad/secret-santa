"""Reminders for people whose card is not filled in yet."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, Optional

import psycopg

from app.auth.base import AuthAdapter
from app.cards import profile_complete
from app.config import Settings
from app.notify import Notifier

TICK_SECONDS = 300


def reminder_tick(settings: Settings, adapter: AuthAdapter,
                  connect: Callable[[], psycopg.Connection], notifier: Optional[Notifier],
                  now: datetime) -> int:
    """Remind people with an incomplete card, once, in the window
    [PROFILES_LOCK_AT - REMINDER_HOURS_BEFORE_LOCK, PROFILES_LOCK_AT).

    Returns how many people were considered. Duplicates are prevented by the
    claim in notify_log, so calling this every few minutes is safe.
    """
    lock_at = settings.profiles_lock_at
    if notifier is None or lock_at is None:
        return 0
    if not (lock_at - timedelta(hours=settings.reminder_hours_before_lock) <= now < lock_at):
        return 0
    roster = adapter.list_participants()
    conn = connect()
    try:
        if conn.execute("SELECT draw_done FROM settings WHERE id = 1").fetchone()["draw_done"]:
            return 0
        cards = {r["tg_id"]: r for r in conn.execute(
            "SELECT * FROM profiles WHERE tg_id = ANY(%s)", ([p.tg_id for p in roster],))}
    finally:
        conn.close()
    targets = [p.tg_id for p in roster if not profile_complete(cards.get(p.tg_id))]
    if targets:
        notifier.notify_fill_reminder(targets, lock_at)
    return len(targets)
