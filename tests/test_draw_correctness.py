"""The same guarantees on the real thing: the draw table after a real draw, run in its transaction."""
import psycopg
import pytest

from app import db
from app.draw import ALREADY_DONE, INVALID_RESULT, DrawError
from app.draw_service import run_draw
from tests.support import ADMIN, AFTER_LOCK, DSN, LOCK, NAMES


def rows(world):
    world.db.rollback()
    return sorted(world.db.execute("SELECT giver_tg_id, receiver_tg_id FROM draw").fetchall(),
                  key=lambda r: r["giver_tg_id"])


def check_table(world, roster=None):
    roster = sorted(roster or NAMES)
    table = rows(world)
    givers = [r["giver_tg_id"] for r in table]
    receivers = [r["receiver_tg_id"] for r in table]
    assert len(table) == len(roster)                              # one row per participant
    assert len(set(givers)) == len(givers) and len(set(receivers)) == len(receivers)   # no duplicates either way
    assert sorted(givers) == roster and sorted(receivers) == roster
    assert all(g != r for g, r in zip(givers, receivers))
    given = {r["giver_tg_id"]: r["receiver_tg_id"] for r in table}
    assert all(given[r] != g for g, r in given.items()), "two people give to each other"
    return [(r["giver_tg_id"], r["receiver_tg_id"]) for r in table]


def test_a_real_draw_leaves_a_one_to_one_table(world):
    world.fill()
    world.draw()
    check_table(world)
    assert world.scalar("SELECT draw_done FROM settings WHERE id = 1") is True


def test_running_it_again_changes_nothing(world):
    world.fill()
    world.draw()
    before = check_table(world)
    stamp = world.scalar("SELECT drawn_at FROM settings WHERE id = 1")
    for force in (False, True):
        r = world.call("POST", "/api/admin/draw", ADMIN, json={"force": force})
        assert r.status_code == 409 and r.json()["error"] == "already_done"
    assert check_table(world) == before
    assert world.scalar("SELECT drawn_at FROM settings WHERE id = 1") == stamp


def test_running_the_service_again_is_refused_and_leaves_the_table_alone(world):
    world.fill()
    world.draw()
    before = check_table(world)
    conn = db.connect(DSN)
    try:
        roster = world.app.state.adapter.list_participants()
        with pytest.raises(DrawError) as e:
            run_draw(conn, roster, [], admin_tg_id=ADMIN, now=AFTER_LOCK, lock_at=LOCK, force=True)
        assert e.value.code == ALREADY_DONE
    finally:
        conn.close()
    assert check_table(world) == before


def test_many_real_draws_in_a_row_are_all_one_to_one(world):
    world.fill()
    seen = set()
    for _ in range(25):
        world.draw()
        seen.add(tuple(check_table(world)))
        r = world.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
        assert r.status_code == 200, r.text
        assert rows(world) == []                                  # a reset leaves no half draw behind
    assert len(seen) > 1                                          # and it is really random


def test_a_pinned_pair_survives_the_real_draw(make_world):
    w = make_world(pinned_pairs=[(1001, 1002)])
    w.fill()
    w.draw()
    assert (1001, 1002) in check_table(w)


def test_the_database_itself_refuses_a_broken_table(world):
    """Even a bug in the code could not leave a person with two Santas or a gift to themselves."""
    world.fill()
    world.draw()
    giver = 1001
    receiver = next(r for g, r in check_table(world) if g == giver)
    other = next(i for i in NAMES if i not in (giver, receiver))
    for sql, params, error in (
        ("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (%s, %s)", (giver, other), psycopg.errors.UniqueViolation),
        ("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (%s, %s)", (4242, receiver), psycopg.errors.UniqueViolation),
        ("INSERT INTO draw (giver_tg_id, receiver_tg_id) VALUES (%s, %s)", (4242, 4242), psycopg.errors.CheckViolation),
    ):
        with pytest.raises(error):
            world.db.execute(sql, params)
        world.db.rollback()
    check_table(world)


def _try_to_draw(world, **kw):
    conn = db.connect(DSN)
    try:
        roster = world.app.state.adapter.list_participants()
        return run_draw(conn, roster, [], admin_tg_id=ADMIN, now=AFTER_LOCK, lock_at=LOCK, force=True, **kw)
    finally:
        conn.close()


def _swap_roster():
    ids = sorted(NAMES)
    return [(ids[0], ids[1]), (ids[1], ids[0]), (ids[2], ids[3]), (ids[3], ids[4]), (ids[4], ids[2])]


def test_a_result_with_a_swap_is_refused_before_anything_is_written(world, monkeypatch, caplog):
    import logging
    import app.draw_service as service
    world.fill()
    monkeypatch.setattr(service, "make_pairs", lambda *a, **k: sorted(_swap_roster()))
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(DrawError) as e:
            _try_to_draw(world)
    assert e.value.code == INVALID_RESULT
    assert rows(world) == [] and world.scalar("SELECT draw_done FROM settings WHERE id = 1") is False
    assert world.scalar("SELECT count(*) FROM admin_audit") == 0
    ids = [str(i) for i in NAMES]
    assert not any(i in caplog.text + str(e.value) + repr(e.value) for i in ids)       # no pair, no id, anywhere


def test_a_swap_that_got_past_the_python_check_is_rolled_back_by_the_database_check(world, monkeypatch, caplog):
    import logging
    import app.draw_service as service
    world.fill()
    monkeypatch.setattr(service, "make_pairs", lambda *a, **k: sorted(_swap_roster()))
    monkeypatch.setattr(service, "check_pairs", lambda *a, **k: True)                  # pretend the first look missed it
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(DrawError) as e:
            _try_to_draw(world)
    assert e.value.code == INVALID_RESULT
    assert rows(world) == []                                                           # the rows it had written are gone
    assert world.scalar("SELECT draw_done FROM settings WHERE id = 1") is False
    assert world.scalar("SELECT drawn_at FROM settings WHERE id = 1") is None
    assert world.scalar("SELECT count(*) FROM admin_audit") == 0
    assert not any(str(i) in caplog.text for i in NAMES)


def test_the_api_answers_a_refused_result_without_pairs_and_the_draw_can_be_run_again(world, monkeypatch):
    import app.draw_service as service
    world.fill()
    real = service.make_pairs
    monkeypatch.setattr(service, "make_pairs", lambda *a, **k: sorted(_swap_roster()))
    world.clock.now = AFTER_LOCK
    r = world.call("POST", "/api/admin/draw", ADMIN, json={"force": False})
    assert r.status_code == 500 and r.json()["error"] == "invalid_result"
    assert not any(str(i) in r.text for i in NAMES)
    monkeypatch.setattr(service, "make_pairs", real)
    assert world.call("POST", "/api/admin/draw", ADMIN, json={"force": False}).status_code == 200
    check_table(world)
