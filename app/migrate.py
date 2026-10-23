"""Apply database migrations: `python -m app.migrate`.

Run by the container entrypoint BEFORE the app starts. Idempotent (only files not
yet applied run, each in its own transaction). Any failure exits non-zero with a
message, so a container never starts on a half-migrated schema.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import psycopg

from app import db
from app.alerts import Alerts

CONNECT_ATTEMPTS = 30      # the database may still be starting; wait up to ~1 minute
CONNECT_PAUSE = 2.0


def run(dsn: str, directory: Path = db.MIGRATIONS_DIR, *, attempts: int = CONNECT_ATTEMPTS,
        pause: float = CONNECT_PAUSE, sleep: Callable[[float], None] = time.sleep,
        alerts: Optional[Alerts] = None) -> int:
    """Returns a process exit code: 0 ok, 1 a migration failed, 2 no DATABASE_URL, 3 no connection."""
    alerts = alerts or Alerts()
    if not dsn:
        alerts.startup_failed("миграции", "", ["DATABASE_URL"])
        print("migrate: DATABASE_URL is not set, refusing to start without a database", file=sys.stderr)
        return 2
    conn = None
    last = ""
    for attempt in range(1, attempts + 1):
        try:
            conn = db.connect(dsn)
            break
        except psycopg.OperationalError as exc:
            last = str(exc).strip().splitlines()[-1] if str(exc).strip() else type(exc).__name__
            print(f"migrate: database not reachable yet (attempt {attempt}/{attempts})", file=sys.stderr)
            if attempt < attempts:
                sleep(pause)
    if conn is None:
        alerts.startup_failed("миграции", "OperationalError")
        print(f"migrate: giving up, cannot connect to the database: {last}", file=sys.stderr)
        return 3
    try:
        applied = db.migrate(conn, directory)
    except Exception as exc:
        alerts.startup_failed("миграции", type(exc).__name__)
        print(f"migrate: FAILED, nothing after the failing file was applied: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(f"migrate: applied {', '.join(applied)}" if applied else "migrate: schema is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(run(os.environ.get("DATABASE_URL", "").strip(), alerts=Alerts.from_env(warn=False)))
