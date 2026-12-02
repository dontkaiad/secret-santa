"""Fill a LOCAL database with a made-up roster, to try the app out.

    DATABASE_URL=postgresql://postgres:demo@127.0.0.1:5432/santa python -m scripts.demo_seed

Everything here is invented: ids 1001-1008, first names, "addresses" in a town that does not exist.
No network is used (the only connection is the database you name), nothing is read from the
environment but DATABASE_URL, and nothing real can be written by accident:

* it refuses a database that is not on this machine (override: --allow-remote, for a throwaway
  database inside a container network);
* it refuses a database that already holds cards of anybody else (a real event is never touched).

It applies the migrations, then writes the cards. Running it again resets the demo cards. Six cards
are complete and two are not, so the organizer screen shows both a ready roster and the
"somebody has not filled in the card" case. It never runs the draw: that is the organizer's button.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Mapping, Optional, Sequence

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app import db

ADMIN_ID = 1001
LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1"}

_ADDRESS = {"addr_country": "Нигдерия", "addr_city": "Вымышленск", "addr_zip": "000000", "addr_phone": "+0 000 000 00 00"}


def _card(name: str, likes: str, dislikes: str, house: int) -> Dict[str, str]:
    return {"name": name, "likes": likes, "dislikes": dislikes, "addr_fio": f"Демо-участник {house}",
            "addr_line": f"ул. Несуществующая, д. {house}, кв. {house}", **_ADDRESS}


# tg_id -> card. Anything not listed in a card stays empty, like a real half-filled one.
DEMO_CARDS: Dict[int, Dict[str, str]] = {
    1001: _card("Анна", "чай, тёплые носки, настольные игры", "духи", 1),
    1002: _card("Борис", "книги про космос, кофе в зёрнах", "сладкое", 2),
    1003: _card("Вера", "акварель, открытки, мёд", "шерсть", 3),
    1004: _card("Глеб", "виниловые пластинки, походные кружки", "носки", 4),
    1005: _card("Дина", "растения в горшках, свечи", "острое", 5),
    1006: _card("Егор", "конструкторы, головоломки", "", 6),
    1007: {"name": "Жанна", "likes": "шоколад", "dislikes": ""},                 # no address yet
    1008: {"name": "Зоя"},                                                       # an empty card
}
DEMO_IDS = sorted(DEMO_CARDS)

_FIELDS = ("name", "likes", "dislikes", "addr_fio", "addr_country", "addr_city", "addr_zip", "addr_line", "addr_phone")


class SeedRefused(Exception):
    """The database is not one this script may write to. The message says why, without the DSN."""


def check_target(dsn: str, allow_remote: bool = False) -> None:
    host = (conninfo_to_dict(dsn).get("host") or "").lower()
    if host.startswith("/"):                      # a unix socket path is this machine too
        return
    if host not in LOCAL_HOSTS and not allow_remote:
        raise SeedRefused("the database is not on this machine; pass --allow-remote only for a throwaway one")


def check_empty_of_strangers(conn: psycopg.Connection) -> None:
    row = conn.execute("SELECT count(*) AS n FROM profiles WHERE NOT (tg_id = ANY(%s))", (DEMO_IDS,)).fetchone()
    conn.commit()
    if row["n"]:
        raise SeedRefused("the database already holds cards that are not demo cards; refusing to touch it")


def seed(conn: psycopg.Connection) -> int:
    """Write (or reset) the demo cards. Returns how many."""
    with conn.transaction():
        for tg_id in DEMO_IDS:
            card = {f: DEMO_CARDS[tg_id].get(f, "") for f in _FIELDS}
            conn.execute(
                "INSERT INTO profiles (tg_id, " + ", ".join(_FIELDS) + ") VALUES (%s, " + ", ".join(["%s"] * len(_FIELDS)) + ") "
                "ON CONFLICT (tg_id) DO UPDATE SET " + ", ".join(f"{f} = EXCLUDED.{f}" for f in _FIELDS) + ", updated_at = now()",
                [tg_id] + [card[f] for f in _FIELDS],
            )
    return len(DEMO_IDS)


def env_hint() -> List[str]:
    return [
        "AUTH_ADAPTER=dev",
        "ALLOW_DEV_AUTH=true",
        "DEV_PARTICIPANTS=" + ",".join(str(i) for i in DEMO_IDS),
        f"ADMIN_TG_IDS={ADMIN_ID}",
    ]


def main(argv: Optional[Sequence[str]] = None, environ: Optional[Mapping[str, str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    environ = os.environ if environ is None else environ
    allow_remote = "--allow-remote" in argv
    unknown = [a for a in argv if a != "--allow-remote"]
    if unknown:
        print("usage: python -m scripts.demo_seed [--allow-remote]", file=sys.stderr)
        return 2
    dsn = (environ.get("DATABASE_URL") or "").strip()
    if not dsn:
        print("demo_seed: set DATABASE_URL to a local database", file=sys.stderr)
        return 2
    try:
        check_target(dsn, allow_remote)
        conn = db.connect(dsn)
    except SeedRefused as exc:
        print(f"demo_seed: {exc}", file=sys.stderr)
        return 3
    except psycopg.Error as exc:
        print(f"demo_seed: cannot connect ({type(exc).__name__})", file=sys.stderr)
        return 3
    try:
        db.migrate(conn)
        check_empty_of_strangers(conn)
        count = seed(conn)
    except SeedRefused as exc:
        print(f"demo_seed: {exc}", file=sys.stderr)
        return 3
    finally:
        conn.close()
    print(f"demo_seed: {count} demo cards written (6 complete, 2 not).")
    print("Run the app with:")
    for line in env_hint():
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
