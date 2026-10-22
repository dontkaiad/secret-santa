"""The participant card: field list, completeness rule and persistence."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Mapping, Optional

import psycopg
from psycopg import sql

CARD_FIELDS = (
    "name", "likes", "dislikes",
    "addr_fio", "addr_country", "addr_city", "addr_zip", "addr_line", "addr_phone",
)
ADDRESS_FIELDS = CARD_FIELDS[3:]

# Longest accepted value per field (characters).
MAX_LENGTHS = {
    "name": 100, "likes": 1000, "dislikes": 1000,
    "addr_fio": 200, "addr_country": 100, "addr_city": 100,
    "addr_zip": 20, "addr_line": 300, "addr_phone": 40,
}

NO_NAME = "Без имени"


def profile_complete(profile: Optional[Mapping]) -> bool:
    """At least one of likes/dislikes, and every address field."""
    if profile is None:
        return False

    def filled(key: str) -> bool:
        return bool((profile.get(key) or "").strip())

    return (filled("likes") or filled("dislikes")) and all(filled(k) for k in ADDRESS_FIELDS)


def display_name(profile: Optional[Mapping], adapter_name: Optional[str]) -> str:
    own = ((profile or {}).get("name") or "").strip()
    return own or adapter_name or NO_NAME


def ensure_card(conn: psycopg.Connection, tg_id: int, name_hint: Optional[str]) -> Dict:
    """Return the person's card, creating an empty one (prefilled name) on first visit."""
    conn.execute(
        "INSERT INTO profiles (tg_id, name) VALUES (%s, %s) ON CONFLICT (tg_id) DO NOTHING",
        (tg_id, name_hint or ""),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM profiles WHERE tg_id = %s", (tg_id,)).fetchone()
    conn.commit()
    return row


def update_card(conn: psycopg.Connection, tg_id: int, changes: Mapping[str, str],
                now: datetime) -> List[str]:
    """Apply `changes`; return the names of the fields whose value actually changed."""
    unknown = set(changes) - set(CARD_FIELDS)
    if unknown:
        raise ValueError("unknown card field")
    with conn.transaction():
        conn.execute("INSERT INTO profiles (tg_id) VALUES (%s) ON CONFLICT (tg_id) DO NOTHING",
                     (tg_id,))
        row = conn.execute("SELECT * FROM profiles WHERE tg_id = %s FOR UPDATE", (tg_id,)).fetchone()
        changed = [f for f in CARD_FIELDS if f in changes and row[f] != changes[f]]
        if changed:
            assignments = sql.SQL(", ").join(
                sql.SQL("{} = %s").format(sql.Identifier(f)) for f in changed
            )
            conn.execute(
                sql.SQL("UPDATE profiles SET {}, updated_at = %s WHERE tg_id = %s").format(assignments),
                [changes[f] for f in changed] + [now, tg_id],
            )
    return changed
