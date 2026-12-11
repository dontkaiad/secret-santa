"""Run the migrations against a real PostgreSQL.

Set TEST_DATABASE_URL to an empty scratch database; CI provides one.
"""
import os

import psycopg
import pytest

from app import db

DSN = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL is not set")


@pytest.fixture()
def conn():
    c = db.connect(DSN)
    c.execute("DROP SCHEMA public CASCADE")
    c.execute("CREATE SCHEMA public")
    c.commit()
    try:
        yield c
    finally:
        c.close()


def _add(conn, *ids):
    for i in ids:
        conn.execute("INSERT INTO profiles (tg_id) VALUES (%s)", (i,))
    conn.commit()


def test_migrate_applies_and_is_idempotent(conn):
    assert db.migrate(conn) == ["001_init.sql", "003_draw_tracking.sql", "004_draw_pickup.sql"]
    assert db.migrate(conn) == []


def test_settings_seeded_with_draw_not_done(conn):
    db.migrate(conn)
    row = conn.execute("SELECT draw_done FROM settings").fetchone()
    assert row["draw_done"] is False


def test_settings_is_single_row(conn):
    db.migrate(conn)
    with pytest.raises(psycopg.errors.Error):
        conn.execute("INSERT INTO settings (id) VALUES (2)")


def test_draw_rejects_self_gift(conn):
    db.migrate(conn)
    _add(conn, 1001)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1001, 1001)")


def test_draw_unique_giver_and_receiver(conn):
    db.migrate(conn)
    _add(conn, 1001, 1002, 1003)
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1001, 1002)")
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1001, 1003)")
    conn.rollback()
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1001, 1002)")
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1003, 1002)")


def test_draw_gift_status_constrained(conn):
    db.migrate(conn)
    _add(conn, 1001, 1002)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO draw (giver_tg_id, receiver_tg_id, gift_status) "
            "VALUES (1001, 1002, 'lost')"
        )


def test_draw_does_not_require_profiles(conn):
    db.migrate(conn)
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (1001, 1002)")
    conn.commit()
    assert conn.execute("SELECT count(*) AS n FROM draw").fetchone()["n"] == 1


def test_admin_audit_action_constrained(conn):
    db.migrate(conn)
    conn.execute("INSERT INTO admin_audit (admin_tg_id, action) VALUES (1001, 'reset')")
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO admin_audit (admin_tg_id, action) VALUES (1001, 'peek')")


def test_notify_log_is_unique_per_kind_and_recipient(conn):
    db.migrate(conn)
    conn.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('draw_done', 1001, 'sending')")
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('draw_done', 1001, 'sent')")
    conn.rollback()
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('draw_done', 1002, 'maybe')")


def test_migrations_are_committed_for_other_connections(conn):
    db.migrate(conn)
    other = db.connect(DSN)
    try:
        row = other.execute("SELECT count(*) AS n FROM schema_migrations").fetchone()
        assert row["n"] == len(db.migration_files())
        assert other.execute("SELECT 1 FROM settings WHERE id = 1").fetchone() is not None
    finally:
        other.close()


# --- 003: the tracking number ------------------------------------------------------------

def test_003_keeps_the_rows_of_a_live_database_and_adds_an_empty_nullable_column(conn, tmp_path):
    """The migration runs on a database that already holds a draw: nothing is lost or rewritten."""
    (tmp_path / "001_init.sql").write_text((db.MIGRATIONS_DIR / "001_init.sql").read_text())
    assert db.migrate(conn, tmp_path) == ["001_init.sql"]
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, gift_status, sent_at) "
                 "VALUES (1001, 1002, 'sent', now()), (1002, 1001, 'pending', NULL)")
    conn.commit()
    assert db.migrate(conn) == ["003_draw_tracking.sql", "004_draw_pickup.sql"]
    rows = conn.execute("SELECT giver_tg_id, gift_status, tracking FROM draw ORDER BY giver_tg_id").fetchall()
    assert [(r["giver_tg_id"], r["gift_status"], r["tracking"]) for r in rows] == [
        (1001, "sent", None), (1002, "pending", None)]
    column = conn.execute("SELECT is_nullable, column_default FROM information_schema.columns "
                          "WHERE table_name = 'draw' AND column_name = 'tracking'").fetchone()
    assert column == {"is_nullable": "YES", "column_default": None}


def test_003_can_be_run_twice(conn):
    db.migrate(conn)
    conn.execute((db.MIGRATIONS_DIR / "003_draw_tracking.sql").read_text())    # IF NOT EXISTS: harmless
    conn.commit()


def test_the_column_holds_up_to_120_characters_and_never_an_empty_string(conn):
    db.migrate(conn)
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, tracking) VALUES (1, 2, %s)", ("я" * 120,))
    for bad, giver in (("я" * 121, 3), ("", 4)):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, tracking) VALUES (%s, %s, %s)",
                         (giver, giver + 10, bad))
        conn.rollback()


# --- 004: where to pick the parcel up ---------------------------------------------------------

def test_004_keeps_the_rows_of_a_live_database_and_adds_an_empty_nullable_column(conn, tmp_path):
    """Run on a database that already holds a draw (with a tracking number on one row): only a column is
    added. Every existing row comes out exactly as it went in, with pickup NULL."""
    for name in ("001_init.sql", "003_draw_tracking.sql"):
        (tmp_path / name).write_text((db.MIGRATIONS_DIR / name).read_text())
    assert db.migrate(conn, tmp_path) == ["001_init.sql", "003_draw_tracking.sql"]
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, gift_status, sent_at, tracking) "
                 "VALUES (1001, 1002, 'sent', now(), 'RB1'), (1002, 1001, 'pending', NULL, NULL)")
    conn.commit()
    before = conn.execute("SELECT * FROM draw ORDER BY giver_tg_id").fetchall()
    assert db.migrate(conn) == ["004_draw_pickup.sql"]
    after = conn.execute("SELECT * FROM draw ORDER BY giver_tg_id").fetchall()
    assert [{k: v for k, v in r.items() if k != "pickup"} for r in after] == before
    assert [r["pickup"] for r in after] == [None, None]
    column = conn.execute("SELECT is_nullable, column_default FROM information_schema.columns "
                          "WHERE table_name = 'draw' AND column_name = 'pickup'").fetchone()
    assert column == {"is_nullable": "YES", "column_default": None}


def test_004_can_be_run_twice(conn):
    db.migrate(conn)
    conn.execute((db.MIGRATIONS_DIR / "004_draw_pickup.sql").read_text())    # IF NOT EXISTS: harmless
    conn.commit()


def test_the_pickup_column_holds_up_to_200_characters_and_never_an_empty_string(conn):
    db.migrate(conn)
    conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, pickup) VALUES (1, 2, %s)", ("я" * 200,))
    for bad, giver in (("я" * 201, 3), ("", 4)):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("INSERT INTO draw (giver_tg_id, receiver_tg_id, pickup) VALUES (%s, %s, %s)",
                         (giver, giver + 10, bad))
        conn.rollback()
