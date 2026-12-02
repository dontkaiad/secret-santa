"""Organizer endpoints. Nothing here ever returns who gives to whom."""
from __future__ import annotations

from datetime import datetime
from typing import List

import psycopg
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict

from app import audit
from app.admin_alerts import PREFIX as ADMIN_ALERT_PREFIX
from app.cards import MAX_LENGTHS, display_name, profile_complete, update_card
from app.config import Settings
from app.deps import current_admin, get_conn, get_now, get_settings
from app.draw import (
    ALREADY_DONE, INCOMPLETE_CARDS, INVALID_PINNED, NO_SOLUTION, NOT_ENOUGH_PARTICIPANTS,
    TOO_EARLY, WRITE_FAILED, DrawError,
)
from app.draw_service import run_draw
from app.errors import ApiError
from app.notify import DRAW_DONE, FILL_REMINDER, GIFT_SENT
from app.phases import can_run_draw, current_phase
from app.routes.public import CardPatch, draw_done

router = APIRouter(prefix="/api/admin")

_DRAW_STATUS = {
    ALREADY_DONE: 409, TOO_EARLY: 409, INCOMPLETE_CARDS: 409,
    NOT_ENOUGH_PARTICIPANTS: 422, INVALID_PINNED: 422, NO_SOLUTION: 422, WRITE_FAILED: 500,
}
# What the organizer is told when the settings rule a draw out. Both internal reasons (a broken
# configuration, or one that leaves no valid draw) answer with the same code and the same words:
# either would otherwise show that something is pinned. Nothing about the cause is given.
_PUBLIC_CODE = {INVALID_PINNED: "invalid_settings", NO_SOLUTION: "invalid_settings"}
# Notification kinds whose failures name a person. Failures of the "your santa
# sent it" notice are only counted: naming the recipient would hint at a pair.
_NAMED_KINDS = (FILL_REMINDER, DRAW_DONE)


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
        "SELECT kind, tg_id, status FROM notify_log WHERE status IN ('failed', 'blocked')"
    ).fetchall()
    unconfirmed = conn.execute(
        "SELECT count(*) AS n FROM notify_log WHERE status = 'sending' AND NOT starts_with(kind, %s)",
        (ADMIN_ALERT_PREFIX,)).fetchone()["n"]
    undelivered = sorted(
        ({"name": names[r["tg_id"]], "kind": r["kind"], "status": r["status"]} for r in failed
         if r["kind"] in _NAMED_KINDS and r["tg_id"] in names),
        key=lambda x: (x["kind"], x["name"].casefold()))
    announced = conn.execute(
        "SELECT count(*) AS n FROM notify_log WHERE kind = %s AND status = 'sent'",
        (DRAW_DONE,)).fetchone()["n"]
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
        # For the write-only "correct a card" form: who can be picked (the id is only
        # a path parameter for the PUT; the page never shows it) and the length limits.
        "participants": sorted(
            ({"id": p.tg_id, "name": names[p.tg_id], "ready": profile_complete(cards.get(p.tg_id))}
             for p in roster), key=lambda x: x["name"].casefold()),
        "limits": MAX_LENGTHS,
        "announced": announced,
        "gifts_sent": sent["sent"],
        "gifts_total": sent["total"],
        "notifications_enabled": request.app.state.notifier is not None,
        "undelivered": undelivered,
        "undelivered_gift_sent": sum(1 for r in failed if r["kind"] == GIFT_SENT),
        "undelivered_count": sum(1 for r in failed if r["kind"] in _NAMED_KINDS + (GIFT_SENT,)),
        "notifications_unconfirmed": unconfirmed,
    }


@router.post("/draw")
def draw(body: DrawBody, request: Request, tasks: BackgroundTasks,
         admin: int = Depends(current_admin),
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
        raise ApiError(_DRAW_STATUS.get(e.code, 500), _PUBLIC_CODE.get(e.code, e.code), **extra) from None
    # run_draw has committed. Sending happens afterwards, in the background, and
    # nothing that goes wrong there can undo the draw.
    request.app.state.alerts.draw_done(len(result.participant_ids), result.incomplete_count, body.force)
    notifier = request.app.state.notifier
    if notifier:
        tasks.add_task(notifier.notify_draw_done, result.participant_ids)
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
        # The next draw is a new mailing; reminders are about cards and stay.
        conn.execute("DELETE FROM notify_log WHERE kind = ANY(%s)", ([DRAW_DONE, GIFT_SENT],))
        # The organizer's own once-only messages (app/admin_alerts.py) start over too.
        conn.execute("DELETE FROM notify_log WHERE starts_with(kind, %s)", (ADMIN_ALERT_PREFIX,))
        conn.execute("UPDATE settings SET draw_done = false, drawn_at = NULL WHERE id = 1")
        audit.record(conn, admin, "reset")
    return {"ok": True}


class ResendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["draw_done", "gift_sent"]
    include_unconfirmed: bool = False


@router.post("/notify/resend")
def resend(body: ResendBody, request: Request, tasks: BackgroundTasks,
           _: int = Depends(current_admin), conn: psycopg.Connection = Depends(get_conn)):
    """Run a mailing again. Idempotent: whoever already got the message is skipped,
    whoever failed or was blocked (e.g. has pressed /start since) is retried."""
    notifier = request.app.state.notifier
    if notifier is None:
        raise ApiError(409, "notifications_disabled")
    if not draw_done(conn):
        raise ApiError(409, "not_drawn")
    if body.kind == DRAW_DONE:
        ids = [p.tg_id for p in request.app.state.adapter.list_participants()]
        job = notifier.notify_draw_done
    else:
        ids = [r["receiver_tg_id"] for r in conn.execute(
            "SELECT receiver_tg_id FROM draw WHERE gift_status = 'sent'")]
        job = notifier.notify_gift_sent
    tasks.add_task(job, ids, manual=True, include_unconfirmed=body.include_unconfirmed)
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
