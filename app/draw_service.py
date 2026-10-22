"""Running the draw against the database: one atomic, run-once transaction.

Notifications are NOT sent here. The caller sends them after this returns,
i.e. after the commit.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Mapping, Optional, Sequence

import psycopg
from psycopg.pq import TransactionStatus

from app.auth.base import Participant
from app.draw import (
    ALREADY_DONE, INCOMPLETE_CARDS, TOO_EARLY, WRITE_FAILED, DrawError, Pair, make_pairs,
)
from app.phases import can_run_draw

logger = logging.getLogger("secret_santa.draw")

_ADDRESS_FIELDS = ("addr_fio", "addr_country", "addr_city", "addr_zip", "addr_line", "addr_phone")


def profile_complete(profile: Optional[Mapping]) -> bool:
    """At least one of likes/dislikes, and every address field."""
    if profile is None:
        return False

    def filled(key: str) -> bool:
        return bool((profile.get(key) or "").strip())

    return (filled("likes") or filled("dislikes")) and all(filled(k) for k in _ADDRESS_FIELDS)


@dataclass(frozen=True)
class DrawResult:
    """Outcome of a draw. Deliberately carries no pairs."""
    participant_ids: List[int] = field(default_factory=list)
    forced: bool = False
    incomplete_count: int = 0


def _write_draw(conn: psycopg.Connection, pairs: Sequence[Pair], now: datetime) -> None:
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (%s, %s)", pairs)
    conn.execute("UPDATE settings SET draw_done = true, drawn_at = %s WHERE id = 1", (now,))


def _write_audit(conn: psycopg.Connection, admin_tg_id: int, action: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO admin_audit (admin_tg_id, action, detail) VALUES (%s, %s, %s)",
        (admin_tg_id, action, detail),
    )


def run_draw(
    conn: psycopg.Connection,
    participants: Sequence[Participant],
    pinned: Sequence[Pair],
    *,
    admin_tg_id: int,
    now: datetime,
    lock_at: Optional[datetime],
    force: bool = False,
    rng: Optional[random.Random] = None,
) -> DrawResult:
    """Run the draw once. Raises DrawError; on any error nothing is written.

    `conn` must be a fresh connection with no open transaction, so the lock on
    `settings` is released by the commit at the end of this function.
    """
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError("run_draw needs a connection without an open transaction")

    ids = [p.tg_id for p in participants]
    with conn.transaction():
        row = conn.execute("SELECT draw_done FROM settings WHERE id = 1 FOR UPDATE").fetchone()
        if row is None:
            raise RuntimeError("settings row is missing; run the migrations")
        if row["draw_done"]:
            raise DrawError(ALREADY_DONE)
        if not can_run_draw(now, lock_at, False):
            raise DrawError(TOO_EARLY)

        pairs = make_pairs(ids, pinned, rng)

        cards = {
            r["tg_id"]: r
            for r in conn.execute("SELECT * FROM profiles WHERE tg_id = ANY(%s)", (ids,))
        }
        incomplete = [
            (cards[p.tg_id]["name"].strip() if p.tg_id in cards else "") or p.name or str(p.tg_id)
            for p in participants
            if not profile_complete(cards.get(p.tg_id))
        ]
        if incomplete and not force:
            raise DrawError(INCOMPLETE_CARDS, incomplete=incomplete)

        failed = False
        try:
            _write_draw(conn, pairs, now)
            _write_audit(
                conn, admin_tg_id,
                "draw_force" if incomplete else "draw",
                f"incomplete={len(incomplete)}" if incomplete else "",
            )
        except psycopg.Error:
            failed = True  # raised below, outside the except, so no DB message is chained
        if failed:
            raise DrawError(WRITE_FAILED)

    logger.info("draw completed for %d participants", len(ids))
    return DrawResult(participant_ids=ids, forced=bool(incomplete), incomplete_count=len(incomplete))
