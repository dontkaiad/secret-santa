"""Endpoints for participants. Every response is about the caller only."""
from __future__ import annotations

import unicodedata
from datetime import datetime, timezone
from typing import Dict, Optional

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from app.cards import (
    ADDRESS_FIELDS, CARD_FIELDS, MAX_LENGTHS, display_name, ensure_card, profile_complete,
    update_card,
)
from app.config import Settings
from app.deps import current_user, get_conn, get_now, get_settings
from app.errors import ApiError
from app.phases import DRAWN, current_phase, profiles_locked

router = APIRouter(prefix="/api")

TRACKING_MAX = 120      # characters; the same number is in migrations/003 and the frontend
PICKUP_MAX = 200        # characters; the same number is in migrations/004 and the frontend


def iso(moment: Optional[datetime]) -> Optional[str]:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


def draw_done(conn: psycopg.Connection) -> bool:
    return conn.execute("SELECT draw_done FROM settings WHERE id = 1").fetchone()["draw_done"]


class CardPatch(BaseModel):
    """Any subset of the card fields. Unknown fields are rejected."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(None, max_length=MAX_LENGTHS["name"])
    likes: Optional[str] = Field(None, max_length=MAX_LENGTHS["likes"])
    dislikes: Optional[str] = Field(None, max_length=MAX_LENGTHS["dislikes"])
    addr_fio: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_fio"])
    addr_country: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_country"])
    addr_city: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_city"])
    addr_zip: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_zip"])
    addr_line: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_line"])
    addr_phone: Optional[str] = Field(None, max_length=MAX_LENGTHS["addr_phone"])

    def changes(self) -> Dict[str, str]:
        return {f: getattr(self, f) for f in CARD_FIELDS if getattr(self, f) is not None}


class SentBody(BaseModel):
    """What the giver may add when marking a gift as sent: an optional tracking number and an optional
    "where to pick it up" (a pickup point or an address). Both are text only, edges trimmed, no control
    characters; at most TRACKING_MAX / PICKUP_MAX characters. Only `tracking` ever goes into the parcel
    link; `pickup` is shown as text. A rejection names the field and never echoes the value (see errors.py)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tracking: Optional[StrictStr] = Field(None, max_length=TRACKING_MAX)
    pickup: Optional[StrictStr] = Field(None, max_length=PICKUP_MAX)

    @field_validator("tracking", "pickup")
    @classmethod
    def _printable(cls, value: Optional[str]) -> Optional[str]:
        # Cc/Cf/Cs/Co/Cn (newlines, tabs, zero-width and bidi marks...) and the line/paragraph separators.
        if value and any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp")
                         for c in value):
            raise ValueError("control characters")
        return value or None            # empty means "not given": NULL, never an empty string


def own_card(row: Dict, locked: bool) -> Dict:
    return {
        **{f: row[f] for f in CARD_FIELDS},
        "ready": profile_complete(row),
        "locked": locked,
        "limits": MAX_LENGTHS,   # the same numbers the PUT validation uses
        "updated_at": iso(row["updated_at"]),
    }


@router.get("/state")
def state(request: Request, tg_id: int = Depends(current_user),
          settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
          conn: psycopg.Connection = Depends(get_conn)):
    settings_row = conn.execute("SELECT draw_done, drawn_at FROM settings WHERE id = 1").fetchone()
    done = settings_row["draw_done"]
    roster = request.app.state.adapter.list_participants()
    cards = {r["tg_id"]: r for r in conn.execute(
        "SELECT * FROM profiles WHERE tg_id = ANY(%s)", ([p.tg_id for p in roster],))}
    people = sorted(
        ({"name": display_name(cards.get(p.tg_id), p.name),
          "ready": profile_complete(cards.get(p.tg_id)),
          "is_me": p.tg_id == tg_id} for p in roster),
        key=lambda x: x["name"].casefold(),
    )
    return {
        "now": iso(now),
        "phase": current_phase(now, settings.profiles_lock_at, done),
        "profiles_locked": profiles_locked(now, settings.profiles_lock_at),
        "lock_at": iso(settings.profiles_lock_at),
        "draw_at": iso(settings.draw_at),
        # When the draw happened: a moment only, for every participant. Nothing about who got whom.
        "drawn_at": iso(settings_row["drawn_at"]) if done else None,
        "gift_deadline": iso(settings.gift_deadline),
        # The zone the page shows every date in (a name); the moments above stay UTC.
        "timezone": settings.display_timezone,
        "event_name": settings.event_name,
        "budget": settings.budget,
        "is_admin": tg_id in settings.admin_tg_ids,
        "participants": people,
    }


@router.get("/me")
def get_me(request: Request, tg_id: int = Depends(current_user),
           settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
           conn: psycopg.Connection = Depends(get_conn)):
    hint = request.app.state.adapter.get_display_name(tg_id)
    row = ensure_card(conn, tg_id, hint)
    return own_card(row, profiles_locked(now, settings.profiles_lock_at))


@router.put("/me")
def put_me(body: CardPatch, tg_id: int = Depends(current_user),
           settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
           conn: psycopg.Connection = Depends(get_conn)):
    if profiles_locked(now, settings.profiles_lock_at):
        raise ApiError(423, "profiles_locked")
    update_card(conn, tg_id, body.changes(), now)
    row = conn.execute("SELECT * FROM profiles WHERE tg_id = %s", (tg_id,)).fetchone()
    return own_card(row, False)


@router.get("/giftee")
def giftee(request: Request, tg_id: int = Depends(current_user),
           settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
           conn: psycopg.Connection = Depends(get_conn)):
    """The caller's own giftee. The only thing that decides who is returned is
    the session; there is no id or query parameter to vary."""
    done = draw_done(conn)
    if current_phase(now, settings.profiles_lock_at, done) != DRAWN:
        return {"drawn": False}
    pair = conn.execute(
        "SELECT receiver_tg_id, gift_status, sent_at, tracking, pickup FROM draw WHERE giver_tg_id = %s",
        (tg_id,)
    ).fetchone()
    if pair is None:
        return {"drawn": True, "assigned": False}
    card = conn.execute("SELECT * FROM profiles WHERE tg_id = %s",
                        (pair["receiver_tg_id"],)).fetchone()
    adapter_name = request.app.state.adapter.get_display_name(pair["receiver_tg_id"])
    return {
        "drawn": True,
        "assigned": True,
        "name": display_name(card, adapter_name),
        "card_ready": profile_complete(card),
        "likes": (card or {}).get("likes", ""),
        "dislikes": (card or {}).get("dislikes", ""),
        "address": {f[len("addr_"):]: (card or {}).get(f, "") for f in ADDRESS_FIELDS},
        "budget": settings.budget,
        "gift_deadline": iso(settings.gift_deadline),
        "gift_status": pair["gift_status"],
        "sent_at": iso(pair["sent_at"]),
        "tracking": pair["tracking"],       # what THIS giver entered; nobody else's row is ever read
        "pickup": pair["pickup"],
    }


@router.get("/gift")
def incoming_gift(tg_id: int = Depends(current_user), conn: psycopg.Connection = Depends(get_conn)):
    """What the CALLER, as a receiver, may know about the gift that is coming to them: whether it was
    sent, when, and the tracking number and the pickup place the giver typed. Nothing else, ever: no id of
    the giver, no name, no card, no flag that says anything about who it is. The row is found by
    receiver_tg_id = the session's user; there is no parameter to vary. Always the same four keys: before
    the draw, before the gift is sent, and for someone nobody gives to, the answer is the same
    {sent: false, sent_at: null, tracking: null, pickup: null}."""
    row = conn.execute(
        "SELECT gift_status, sent_at, tracking, pickup FROM draw WHERE receiver_tg_id = %s", (tg_id,)
    ).fetchone()
    if row is None or row["gift_status"] != "sent":
        return {"sent": False, "sent_at": None, "tracking": None, "pickup": None}
    return {"sent": True, "sent_at": iso(row["sent_at"]), "tracking": row["tracking"],
            "pickup": row["pickup"]}


@router.post("/giftee/sent")
def mark_sent(body: SentBody, request: Request, tasks: BackgroundTasks,
              tg_id: int = Depends(current_user), now: datetime = Depends(get_now),
              conn: psycopg.Connection = Depends(get_conn)):
    if not draw_done(conn):
        raise ApiError(409, "not_drawn")
    first = conn.execute(
        "UPDATE draw SET gift_status = 'sent', sent_at = %s, tracking = %s, pickup = %s "
        "WHERE giver_tg_id = %s AND gift_status = 'pending' RETURNING receiver_tg_id",
        (now, body.tracking, body.pickup, tg_id)).fetchone()
    conn.commit()                       # notify only after the change is saved
    notifier = request.app.state.notifier
    if first and notifier:
        tasks.add_task(notifier.notify_gift_sent, [first["receiver_tg_id"]])
    pair = conn.execute(
        "SELECT gift_status, sent_at, tracking, pickup FROM draw WHERE giver_tg_id = %s", (tg_id,)
    ).fetchone()
    if pair is None:
        raise ApiError(404, "not_assigned")
    return {"gift_status": pair["gift_status"], "sent_at": iso(pair["sent_at"]),
            "tracking": pair["tracking"], "pickup": pair["pickup"]}
