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
    yield c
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
