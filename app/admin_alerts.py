"""Messages to the organizer's ops topic about how the card collection is going.

Five events, each sent ONCE, however often the check runs and however often the container restarts:

1. a card became complete                     "заполнено карточек N из M"        (once for every N)
2. every card is complete                     "все M карточек заполнены, ..."    (once for every M)
3. PROFILES_LOCK_AT has come                  "карточки закрыты. Заполнено N из M, не заполнено K"
4. DRAW_AT has come and nobody has drawn      "время жеребьёвки. ..."
5. 24 hours before the lock, cards missing    "до закрытия карточек 24 часа, не заполнено K"

* Counters only. The texts are built from four integers (`Counts`) and fixed words, and nothing else
  is ever passed to them: no names, ids, addresses, pairs. The tests search the texts for the
  real data of the test roster.
* Once-only, with the same claim the participants' mailings use: before sending, the row
  (kind, tg_id = 0) is taken in notify_log; a restart finds it and stays quiet. A row left in
  'sending' by a crash is not resent (at most once); one that failed is tried again, up to
  MAX_ATTEMPTS. The progress kind carries its number (`admin_progress_3`), so every N is its own slot.
  A draw reset deletes every `admin_*` row (see routes/admin.py): the next round starts clean.
* Late is better than never: a check that finds a time event long past (a deploy after the lock)
  still sends it once, with the line "с опозданием".
* Silent without TG_LOG_BOT_TOKEN / TG_LOG_CHAT_ID, like every other alert: nothing is claimed.
* Nothing is sent once the draw has been run.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, List, Optional

import psycopg

from app.alerts import Alerts, format_alert
from app.auth.base import AuthAdapter
from app.cards import profile_complete
from app.config import Settings
from app.notify import claim_slot

logger = logging.getLogger("secret_santa.admin_alerts")

TICK_SECONDS = 60
PREFIX = "admin_"                        # every kind starts with this; a draw reset deletes them all
SLOT = 0                                 # the "recipient" of these rows: nobody in particular
MAX_ATTEMPTS = 5                         # delivery tries for one event
LATE_AFTER = timedelta(minutes=15)       # older than this when found: "с опозданием"
REMIND_BEFORE_LOCK = timedelta(hours=24)
MIN_DRAW = 3                             # fewer people cannot be drawn, so "you may draw" would be false

KIND_PROGRESS = PREFIX + "progress_"     # + N
KIND_ALL_READY = PREFIX + "all_ready_"   # + M
KIND_LOCK_SOON = PREFIX + "lock_in_24h"
KIND_LOCKED = PREFIX + "locked"
KIND_DRAW_TIME = PREFIX + "draw_time"


@dataclass(frozen=True)
class Counts:
    ready: int          # complete cards
    total: int          # participants

    @property
    def missing(self) -> int:
        return self.total - self.ready


@dataclass(frozen=True)
class Event:
    kind: str
    text: str
    silent: bool = False


def _message(emoji: str, word: str, title: str, late: bool) -> str:
    return format_alert(emoji, word, title, "с опозданием" if late else "")


def due_events(now: datetime, lock_at: Optional[datetime], draw_at: Optional[datetime],
               counts: Counts) -> List[Event]:
    """Every event whose condition holds right now, in the order they should go out. Pure: no I/O."""
    n, m, k = counts.ready, counts.total, counts.missing
    out: List[Event] = []

    if m >= MIN_DRAW and n == m:
        out.append(Event(f"{KIND_ALL_READY}{m}", _message(
            "📋", "cards", f"Санта: все {m} карточек заполнены, можно запускать жеребьёвку", False)))
    elif n > 0:
        out.append(Event(f"{KIND_PROGRESS}{n}", _message(
            "📋", "cards", f"Санта: заполнено карточек {n} из {m}", False), silent=True))

    if lock_at is not None:
        soon = lock_at - REMIND_BEFORE_LOCK
        if soon <= now < lock_at and k > 0:
            late = now - soon > LATE_AFTER
            title = ("Санта: до закрытия карточек меньше 24 часов" if late
                     else "Санта: до закрытия карточек 24 часа") + f", не заполнено {k}"
            out.append(Event(KIND_LOCK_SOON, _message("⏰", "deadline", title, late)))
        if now >= lock_at:
            out.append(Event(KIND_LOCKED, _message(
                "🔒", "deadline", f"Санта: карточки закрыты. Заполнено {n} из {m}, не заполнено {k}",
                now - lock_at > LATE_AFTER)))

    if draw_at is not None:
        # The draw cannot run before the lock, so "run it" is only true from the later of the two.
        due = max(draw_at, lock_at) if lock_at is not None else draw_at
        if now >= due:
            title = f"Санта: время жеребьёвки. Заполнено {n} из {m}. Запусти её в админке"
            if k > 0:
                title += f" (не заполнено {k}, без force жеребьёвка откажет)"
            out.append(Event(KIND_DRAW_TIME, _message("🎲", "deadline", title, now - due > LATE_AFTER)))
    return out


def admin_tick(settings: Settings, adapter: AuthAdapter, connect: Callable[[], psycopg.Connection],
               alerts: Alerts, now: datetime) -> List[str]:
    """Send whatever is due and not sent yet. Returns the kinds delivered by THIS call."""
    if not alerts.enabled:
        return []
    roster = adapter.list_participants()
    conn = connect()
    try:
        if conn.execute("SELECT draw_done FROM settings WHERE id = 1").fetchone()["draw_done"]:
            return []
        cards = {r["tg_id"]: r for r in conn.execute(
            "SELECT * FROM profiles WHERE tg_id = ANY(%s)", ([p.tg_id for p in roster],))}
        counts = Counts(sum(1 for p in roster if profile_complete(cards.get(p.tg_id))), len(roster))
        delivered: List[str] = []
        for event in due_events(now, settings.profiles_lock_at, settings.draw_at, counts):
            if not claim_slot(conn, event.kind, SLOT, ("failed",), MAX_ATTEMPTS):
                continue
            ok = alerts.deliver(event.text, silent=event.silent)
            conn.execute(
                "UPDATE notify_log SET status = %s, error = %s, updated_at = now() "
                "WHERE kind = %s AND tg_id = %s",
                ("sent" if ok else "failed", "" if ok else "not_delivered", event.kind, SLOT))
            conn.commit()
            if ok:
                delivered.append(event.kind)
                logger.info("organizer alert sent: %s", event.kind)
        return delivered
    finally:
        conn.close()
