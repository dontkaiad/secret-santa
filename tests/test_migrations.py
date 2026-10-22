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
    assert db.migrate(conn) == ["001_init.sql"]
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
        assert row["n"] == 1
        assert other.execute("SELECT 1 FROM settings WHERE id = 1").fetchone() is not None
    finally:
        other.close()
