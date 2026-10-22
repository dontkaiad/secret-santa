import os

import psycopg
import pytest

from app import db
from app.migrate import run

DSN = os.environ.get("TEST_DATABASE_URL", "")
needs_db = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL is not set")


@pytest.fixture()
def clean():
    c = db.connect(DSN)
    try:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        c.commit()
    finally:
        c.close()


def test_refuses_to_run_without_a_database_url(capsys):
    assert run("") == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err


def test_gives_up_loudly_when_the_database_never_answers(capsys):
    sleeps = []
    code = run("postgresql://nobody:x@127.0.0.1:1/none", attempts=3, pause=0.5, sleep=sleeps.append)
    err = capsys.readouterr().err
    assert code == 3 and "giving up" in err and "attempt 3/3" in err
    assert sleeps == [0.5, 0.5]                          # waits between attempts, not after the last
    assert "x@" not in err                               # the password never reaches the output


@needs_db
def test_applies_then_reports_up_to_date(clean, capsys):
    assert run(DSN) == 0
    assert "applied 001_init.sql" in capsys.readouterr().out
    assert run(DSN) == 0
    assert "up to date" in capsys.readouterr().out


@needs_db
def test_a_broken_migration_fails_loudly_and_leaves_nothing_half_done(clean, tmp_path, capsys):
    (tmp_path / "001_ok.sql").write_text("CREATE TABLE fine (id INT);")
    (tmp_path / "002_bad.sql").write_text("CREATE TABLE half (id INT); SELECT * FROM does_not_exist;")
    assert run(DSN, tmp_path) == 1
    assert "FAILED" in capsys.readouterr().err
    c = db.connect(DSN)
    try:
        names = [r["name"] for r in c.execute("SELECT name FROM schema_migrations")]
        tables = {r["tablename"] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    finally:
        c.close()
    assert names == ["001_ok.sql"] and "half" not in tables      # the failed file rolled back entirely


@needs_db
def test_the_lock_is_released_so_a_second_run_can_go(clean):
    assert run(DSN) == 0
    c = db.connect(DSN)
    try:
        held = c.execute("SELECT count(*) AS n FROM pg_locks WHERE locktype = 'advisory'").fetchone()["n"]
    finally:
        c.close()
    assert held == 0
