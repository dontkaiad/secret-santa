import os
import threading
import time
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

import app.draw_service as svc
from app import db
from app.auth.base import Participant
from app.draw import (
    ALREADY_DONE, INCOMPLETE_CARDS, INVALID_PINNED, NO_SOLUTION, NOT_ENOUGH_PARTICIPANTS,
    TOO_EARLY, WRITE_FAILED, DrawError,
)
from app.draw_service import profile_complete, run_draw

DSN = os.environ.get("TEST_DATABASE_URL", "")
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
LOCK = NOW - timedelta(days=1)
ADMIN = 1001
IDS = [1001, 1002, 1003, 1004, 1005]


@pytest.fixture()
def conn():
    if not DSN:
        pytest.skip("TEST_DATABASE_URL is not set")
    c = db.connect(DSN)
    try:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        c.commit()
        db.migrate(c)
        yield c
    finally:
        c.close()


def people(*ids):
    return [Participant(tg_id=i, name=f"Участник {i}") for i in ids]


def card(conn, tg_id, **overrides):
    values = dict(name=f"Участник {tg_id}", likes="книги", dislikes="", addr_fio="Имя Фамилия",
                  addr_country="Страна", addr_city="Город", addr_zip="000000",
                  addr_line="Улица 1", addr_phone="+0 000")
    values.update(overrides)
    cols = ", ".join(["tg_id"] + list(values))
    marks = ", ".join(["%s"] * (len(values) + 1))
    conn.execute(f"INSERT INTO profiles ({cols}) VALUES ({marks})", [tg_id] + list(values.values()))
    conn.commit()


def fill_all(conn, ids=IDS):
    for i in ids:
        card(conn, i)


def state(conn):
    conn.rollback()
    n = conn.execute("SELECT count(*) AS n FROM draw").fetchone()["n"]
    done = conn.execute("SELECT draw_done FROM settings").fetchone()["draw_done"]
    audit = conn.execute("SELECT count(*) AS n FROM admin_audit").fetchone()["n"]
    return n, done, audit


def run(conn, ids=IDS, pinned=(), **kw):
    kw.setdefault("admin_tg_id", ADMIN)
    kw.setdefault("now", NOW)
    kw.setdefault("lock_at", LOCK)
    return run_draw(conn, people(*ids), pinned, **kw)


# --- profile_complete -------------------------------------------------------

FULL = dict(likes="x", dislikes="", addr_fio="x", addr_country="x", addr_city="x",
            addr_zip="x", addr_line="x", addr_phone="x")


def test_profile_complete_rules():
    assert profile_complete(FULL)
    assert profile_complete({**FULL, "likes": "", "dislikes": "y"})
    assert not profile_complete({**FULL, "likes": "  ", "dislikes": ""})
    assert not profile_complete({**FULL, "addr_zip": ""})
    assert not profile_complete({**FULL, "addr_phone": "   "})
    assert not profile_complete(None)


# --- happy path -------------------------------------------------------------

def test_draw_writes_everything_atomically(conn):
    fill_all(conn)
    result = run(conn)
    n, done, audit = state(conn)
    assert (n, done, audit) == (5, True, 1)
    row = conn.execute("SELECT drawn_at FROM settings").fetchone()
    assert row["drawn_at"] == NOW
    assert result.forced is False and result.incomplete_count == 0
    assert result.participant_ids == IDS


def test_draw_rows_are_valid(conn):
    fill_all(conn)
    run(conn)
    rows = conn.execute("SELECT giver_tg_id g, receiver_tg_id r FROM draw").fetchall()
    assert all(r["g"] != r["r"] for r in rows)
    assert sorted(r["g"] for r in rows) == IDS and sorted(r["r"] for r in rows) == IDS


def test_pinned_pair_is_stored(conn):
    fill_all(conn)
    run(conn, pinned=[(1002, 1004)])
    row = conn.execute("SELECT receiver_tg_id FROM draw WHERE giver_tg_id = 1002").fetchone()
    assert row["receiver_tg_id"] == 1004


def test_audit_and_result_hold_no_pairs(conn):
    fill_all(conn)
    result = run(conn, pinned=[(1002, 1004)])
    audit = conn.execute("SELECT action, detail, target_tg_id FROM admin_audit").fetchone()
    assert audit == {"action": "draw", "detail": "", "target_tg_id": None}
    assert not hasattr(result, "pairs")
    assert "1004" not in repr(result).replace(str(IDS), "")


# --- run-once and timing ----------------------------------------------------

def test_second_run_is_refused_and_changes_nothing(conn):
    fill_all(conn)
    run(conn)
    before = conn.execute("SELECT giver_tg_id g, receiver_tg_id r FROM draw ORDER BY 1").fetchall()
    conn.rollback()  # end the read transaction; run_draw needs a clean connection
    with pytest.raises(DrawError) as exc:
        run(conn)
    assert exc.value.code == ALREADY_DONE
    after = conn.execute("SELECT giver_tg_id g, receiver_tg_id r FROM draw ORDER BY 1").fetchall()
    assert before == after
    assert state(conn)[2] == 1


def test_before_lock_is_refused_even_with_force(conn):
    fill_all(conn)
    with pytest.raises(DrawError) as exc:
        run(conn, lock_at=NOW + timedelta(hours=1), force=True)
    assert exc.value.code == TOO_EARLY
    assert state(conn) == (0, False, 0)


def test_no_lock_configured_allows_the_draw(conn):
    fill_all(conn)
    run(conn, lock_at=None)
    assert state(conn)[1] is True


# --- roster and pinned errors write nothing ---------------------------------

@pytest.mark.parametrize("n", [1, 2])
def test_too_few_participants(conn, n):
    fill_all(conn, IDS[:n])
    with pytest.raises(DrawError) as exc:
        run(conn, ids=IDS[:n])
    assert exc.value.code == NOT_ENOUGH_PARTICIPANTS
    assert state(conn) == (0, False, 0)


def test_pinned_outside_roster(conn):
    fill_all(conn)
    with pytest.raises(DrawError) as exc:
        run(conn, pinned=[(1001, 9999)])
    assert exc.value.code == INVALID_PINNED
    assert state(conn) == (0, False, 0)


def test_impossible_pinned(conn):
    ids = IDS[:4]
    fill_all(conn, ids)
    with pytest.raises(DrawError) as exc:
        run(conn, ids=ids, pinned=[(1001, 1002), (1002, 1003), (1003, 1001)])
    assert exc.value.code == NO_SOLUTION
    assert state(conn) == (0, False, 0)


# --- incomplete cards -------------------------------------------------------

@pytest.mark.parametrize("bad", [
    dict(addr_zip=""),
    dict(addr_line="   "),
    dict(likes="", dislikes=""),
])
def test_incomplete_card_blocks_the_draw(conn, bad):
    fill_all(conn, IDS[:4])
    card(conn, 1005, **bad)
    with pytest.raises(DrawError) as exc:
        run(conn)
    assert exc.value.code == INCOMPLETE_CARDS
    assert exc.value.incomplete == ["Участник 1005"]
    assert state(conn) == (0, False, 0)


def test_missing_profile_blocks_and_is_named_without_pairs(conn):
    fill_all(conn, IDS[:4])
    with pytest.raises(DrawError) as exc:
        run(conn)
    assert exc.value.incomplete == ["Участник 1005"]  # from the adapter's name
    assert "1005" not in f"{exc.value!r}"


def test_only_one_of_likes_dislikes_is_enough(conn):
    fill_all(conn, IDS[:3])
    card(conn, 1004, likes="", dislikes="лакрица")
    card(conn, 1005, likes="чай", dislikes="")
    run(conn)
    assert state(conn)[1] is True


def test_force_runs_with_incomplete_cards_and_audits_the_count(conn):
    fill_all(conn, IDS[:3])
    card(conn, 1004, addr_zip="")          # incomplete card
    #                                         1005 has no profile row at all
    result = run(conn, force=True)
    assert state(conn) == (5, True, 1)
    assert result.forced is True and result.incomplete_count == 2
    audit = conn.execute("SELECT action, detail FROM admin_audit").fetchone()
    assert audit == {"action": "draw_force", "detail": "incomplete=2"}


# --- rollback ---------------------------------------------------------------

def test_failure_while_writing_rolls_everything_back(conn, monkeypatch):
    fill_all(conn)

    def boom(*a, **k):
        raise psycopg.errors.UniqueViolation("Key (receiver_tg_id)=(1002) already exists")

    monkeypatch.setattr(svc, "_write_audit", boom)
    with pytest.raises(DrawError) as exc:
        run(conn)
    assert exc.value.code == WRITE_FAILED
    assert exc.value.__context__ is None
    assert "1002" not in f"{exc.value} {exc.value!r}"
    assert state(conn) == (0, False, 0)      # draw empty, draw_done still false


def test_can_run_again_after_a_rolled_back_attempt(conn, monkeypatch):
    fill_all(conn)
    monkeypatch.setattr(svc, "_write_audit",
                        lambda *a, **k: (_ for _ in ()).throw(psycopg.errors.Error("x")))
    with pytest.raises(DrawError):
        run(conn)
    monkeypatch.undo()
    run(conn)
    assert state(conn) == (5, True, 1)


def test_needs_a_clean_connection(conn):
    fill_all(conn)
    conn.execute("SELECT 1")                  # opens an implicit transaction
    with pytest.raises(RuntimeError):
        run(conn)


# --- concurrency ------------------------------------------------------------

def test_concurrent_run_waits_for_the_lock_and_then_sees_draw_done(conn):
    fill_all(conn)
    holder = db.connect(DSN)
    outcome = {}

    def worker():
        c = db.connect(DSN)
        try:
            run(c)
            outcome["code"] = "ran"
        except DrawError as e:
            outcome["code"] = e.code
        finally:
            c.close()

    try:
        holder.execute("SELECT 1 FROM settings WHERE id = 1 FOR UPDATE")
        t = threading.Thread(target=worker)
        t.start()
        time.sleep(0.5)
        assert t.is_alive(), "the second draw should be blocked on the settings lock"
        holder.execute("UPDATE settings SET draw_done = true")
        holder.commit()
        t.join(10)
        assert not t.is_alive()
    finally:
        holder.close()
    assert outcome["code"] == ALREADY_DONE
    assert state(conn)[0] == 0
