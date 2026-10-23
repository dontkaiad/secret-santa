"""Running the draw against the database: one atomic, run-once transaction.

Notifications are NOT sent here. The caller sends them after this returns,
i.e. after the commit.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Sequence

import psycopg
from psycopg.pq import TransactionStatus

from app import audit
from app.auth.base import Participant
from app.cards import NO_NAME, profile_complete
from app.draw import (
    ALREADY_DONE, INCOMPLETE_CARDS, INVALID_RESULT, TOO_EARLY, WRITE_FAILED, DrawError, Pair, check_pairs,
    make_pairs,
)
from app.phases import can_run_draw

logger = logging.getLogger("secret_santa.draw")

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


def _refuse_swaps_in_the_table(conn: psycopg.Connection) -> None:
    """Last look, inside the transaction and before the commit, at what was actually written:
    nobody gives to someone who gives back. A hit rolls the whole draw back; nothing is logged."""
    swap = conn.execute(
        "SELECT 1 FROM draw a JOIN draw b ON a.giver_tg_id = b.receiver_tg_id "
        "AND a.receiver_tg_id = b.giver_tg_id LIMIT 1").fetchone()
    if swap is not None:
        raise DrawError(INVALID_RESULT)


def _write_audit(conn: psycopg.Connection, admin_tg_id: int, action: str, detail: str) -> None:
    audit.record(conn, admin_tg_id, action, detail=detail)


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
        if not check_pairs(pairs, ids):                 # a second opinion before anything is written
            raise DrawError(INVALID_RESULT)

        cards = {
            r["tg_id"]: r
            for r in conn.execute("SELECT * FROM profiles WHERE tg_id = ANY(%s)", (ids,))
        }
        incomplete = [
            (cards[p.tg_id]["name"].strip() if p.tg_id in cards else "") or p.name or NO_NAME
            for p in participants
            if not profile_complete(cards.get(p.tg_id))
        ]
        if incomplete and not force:
            raise DrawError(INCOMPLETE_CARDS, incomplete=incomplete)

        failed = False
        try:
            _write_draw(conn, pairs, now)
            _refuse_swaps_in_the_table(conn)
            _write_audit(
                conn, admin_tg_id,
                "draw_force" if incomplete else "draw",
                audit.count_detail("incomplete", len(incomplete)) if incomplete else "",
            )
        except psycopg.Error:
            failed = True  # raised below, outside the except, so no DB message is chained
        if failed:
            raise DrawError(WRITE_FAILED)

    logger.info("draw completed for %d participants", len(ids))
    return DrawResult(participant_ids=ids, forced=bool(incomplete), incomplete_count=len(incomplete))
