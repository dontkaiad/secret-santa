"""Database helpers: connection and a tiny forward-only migration runner."""
from __future__ import annotations

from pathlib import Path
from typing import List

import psycopg
from psycopg.rows import dict_row

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

# Held while migrating, so two containers starting together cannot apply the same file twice.
_MIGRATION_LOCK_ID = 7_410_052_026


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, row_factory=dict_row)


def migration_files(directory: Path = MIGRATIONS_DIR) -> List[Path]:
    return sorted(directory.glob("*.sql"))


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> List[str]:
    """Apply not-yet-applied *.sql files in name order, one transaction each.

    Returns the names applied in this run.
    """
    conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_ID,))
    conn.commit()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        conn.commit()
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        conn.commit()  # end the read transaction so each migration below is a real transaction
        applied: List[str] = []
        for path in migration_files(directory):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
        return applied
    finally:
        conn.rollback()
        conn.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_ID,))
        conn.commit()
