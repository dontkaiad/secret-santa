"""Print who is in the game and whose card is ready. Read-only.

Usage:  python -m scripts.list_participants
Needs the same environment as the app (DATABASE_URL and the auth settings).
"""
from __future__ import annotations

from app import db
from app.auth import load_adapter
from app.cards import display_name, profile_complete
from app.config import load_settings


def collect(adapter, connect):
    """[(name, ready)] for everyone the adapter lists, sorted by name."""
    roster = adapter.list_participants()
    conn = connect()
    try:
        cards = {r["tg_id"]: r for r in conn.execute(
            "SELECT * FROM profiles WHERE tg_id = ANY(%s)", ([p.tg_id for p in roster],))}
    finally:
        conn.close()
    rows = [(display_name(cards.get(p.tg_id), p.name), profile_complete(cards.get(p.tg_id)))
            for p in roster]
    return sorted(rows, key=lambda r: r[0].casefold())


def main() -> None:
    settings = load_settings()
    rows = collect(load_adapter(settings), lambda: db.connect(settings.database_url))
    for name, ready in rows:
        print(f"{'[x]' if ready else '[ ]'} {name}")
    print(f"\n{sum(ready for _, ready in rows)}/{len(rows)} cards ready")


if __name__ == "__main__":
    main()
