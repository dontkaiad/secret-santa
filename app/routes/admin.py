"""Organizer endpoints. Nothing here ever returns who gives to whom."""
from __future__ import annotations

from datetime import datetime
from typing import List

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app import audit
from app.cards import NO_NAME, display_name, profile_complete, update_card
from app.config import Settings
from app.deps import current_admin, get_conn, get_now, get_settings
from app.draw import (
    ALREADY_DONE, INCOMPLETE_CARDS, INVALID_PINNED, NO_SOLUTION, NOT_ENOUGH_PARTICIPANTS,
    TOO_EARLY, WRITE_FAILED, DrawError,
)
from app.draw_service import run_draw
from app.errors import ApiError
from app.phases import can_run_draw, current_phase
from app.routes.public import CardPatch, draw_done

router = APIRouter(prefix="/api/admin")

_DRAW_STATUS = {
    ALREADY_DONE: 409, TOO_EARLY: 409, INCOMPLETE_CARDS: 409,
    NOT_ENOUGH_PARTICIPANTS: 422, INVALID_PINNED: 422, NO_SOLUTION: 422, WRITE_FAILED: 500,
}
# Notification kinds whose failures name a person. Failures of the "your santa
# sent it" notice are only counted: naming the recipient would hint at a pair.
_NAMED_KINDS = ("fill_reminder", "draw_done")


class DrawBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    force: bool = False


class ConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False


class AdminEdit(CardPatch):
    confirm: bool = False


@router.get("/status")
def status(request: Request, _: int = Depends(current_admin),
           settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
           conn: psycopg.Connection = Depends(get_conn)):
    done = draw_done(conn)
    roster = request.app.state.adapter.list_participants()
    ids = [p.tg_id for p in roster]
    cards = {r["tg_id"]: r for r in conn.execute(
        "SELECT * FROM profiles WHERE tg_id = ANY(%s)", (ids,))}
    incomplete = sorted(
        (display_name(cards.get(p.tg_id), p.name) for p in roster
         if not profile_complete(cards.get(p.tg_id))), key=str.casefold)
    names = {p.tg_id: display_name(cards.get(p.tg_id), p.name) for p in roster}

    failed = conn.execute(
        "SELECT DISTINCT kind, tg_id FROM notify_log n WHERE NOT ok AND NOT EXISTS "
        "(SELECT 1 FROM notify_log o WHERE o.kind = n.kind AND o.tg_id = n.tg_id AND o.ok)"
    ).fetchall()
    undelivered = sorted(
        ({"name": names[r["tg_id"]], "kind": r["kind"]} for r in failed
         if r["kind"] in _NAMED_KINDS and r["tg_id"] in names),
        key=lambda x: (x["kind"], x["name"].casefold()))
    sent = conn.execute(
        "SELECT count(*) FILTER (WHERE gift_status = 'sent') AS sent, count(*) AS total FROM draw"
    ).fetchone()
    return {
        "phase": current_phase(now, settings.profiles_lock_at, done),
        "draw_done": done,
        "can_run_draw": can_run_draw(now, settings.profiles_lock_at, done),
        "participants_total": len(roster),
        "participants_ready": len(roster) - len(incomplete),
        "incomplete": incomplete,
        "gifts_sent": sent["sent"],
        "gifts_total": sent["total"],
        "undelivered": undelivered,
        "undelivered_gift_sent": sum(1 for r in failed if r["kind"] == "gift_sent"),
    }


@router.post("/draw")
def draw(body: DrawBody, request: Request, admin: int = Depends(current_admin),
         settings: Settings = Depends(get_settings), now: datetime = Depends(get_now),
         conn: psycopg.Connection = Depends(get_conn)):
    roster = request.app.state.adapter.list_participants()
    try:
        result = run_draw(conn, roster, settings.pinned_pairs, admin_tg_id=admin, now=now,
                          lock_at=settings.profiles_lock_at, force=body.force)
    except DrawError as e:
        extra = {"message": str(e)}
        if e.code == INCOMPLETE_CARDS:
            extra.update(incomplete=e.incomplete, incomplete_count=len(e.incomplete))
        raise ApiError(_DRAW_STATUS.get(e.code, 500), e.code, **extra) from None
    return {"ok": True, "participants": len(result.participant_ids), "forced": result.forced}


@router.post("/reset")
def reset(body: ConfirmBody, admin: int = Depends(current_admin),
          conn: psycopg.Connection = Depends(get_conn)):
    if not body.confirm:
        raise ApiError(400, "confirmation_required")
    with conn.transaction():
        row = conn.execute("SELECT draw_done FROM settings WHERE id = 1 FOR UPDATE").fetchone()
        if not row["draw_done"]:
            raise ApiError(409, "not_drawn")
        conn.execute("DELETE FROM draw")
        conn.execute("UPDATE settings SET draw_done = false, drawn_at = NULL WHERE id = 1")
        audit.record(conn, admin, "reset")
    return {"ok": True}


@router.put("/profiles/{tg_id}")
def edit_profile(tg_id: int, body: AdminEdit, request: Request,
                 admin: int = Depends(current_admin), now: datetime = Depends(get_now),
                 conn: psycopg.Connection = Depends(get_conn)):
    """Write-only: reports which fields changed, never their values."""
    if not body.confirm:
        raise ApiError(400, "confirmation_required")
    changes = body.changes()
    if not changes:
        raise ApiError(422, "no_fields")
    if not request.app.state.adapter.has_access(tg_id):
        raise ApiError(404, "not_found")
    changed: List[str] = update_card(conn, tg_id, changes, now)
    if changed:
        audit.record(conn, admin, "edit_profile", target_tg_id=tg_id,
                     detail=audit.fields_detail(changed))
        conn.commit()
    return {"updated_fields": changed}
