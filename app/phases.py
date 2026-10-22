"""Event phases derived from time and whether the draw has been run.

    collecting -> locked -> drawn

* collecting: before PROFILES_LOCK_AT; cards are editable.
* locked: lock time passed, draw not run yet.
* drawn: the draw has been run.

If no lock time is configured there is no time lock: the phase stays
`collecting` until the draw, cards stay editable, and the draw may run at any
moment. All datetimes are timezone-aware.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

COLLECTING = "collecting"
LOCKED = "locked"
DRAWN = "drawn"


def current_phase(now: datetime, lock_at: Optional[datetime], draw_done: bool) -> str:
    if draw_done:
        return DRAWN
    if lock_at is not None and now >= lock_at:
        return LOCKED
    return COLLECTING


def profiles_locked(now: datetime, lock_at: Optional[datetime]) -> bool:
    """True when participants may no longer edit their cards."""
    return lock_at is not None and now >= lock_at


def can_run_draw(now: datetime, lock_at: Optional[datetime], draw_done: bool) -> bool:
    """The draw runs once, by hand, and not before the lock (if one is set)."""
    return not draw_done and (lock_at is None or now >= lock_at)
