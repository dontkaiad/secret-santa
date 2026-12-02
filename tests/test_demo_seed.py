"""The demo seed: made-up people only, local databases only, never anyone else's cards."""
import re
from pathlib import Path

import pytest

from app import db
from app.cards import profile_complete
from scripts import demo_seed
from tests.support import DSN


def rows(conn):
    out = conn.execute("SELECT * FROM profiles ORDER BY tg_id").fetchall()
    conn.commit()
    return out


@pytest.fixture()
def conn(make_world):
    make_world()                       # a clean, migrated schema
    c = db.connect(DSN)
    yield c
    c.close()


def test_it_writes_eight_made_up_cards_six_of_them_complete(conn):
    assert demo_seed.seed(conn) == 8
    cards = rows(conn)
    assert [r["tg_id"] for r in cards] == list(range(1001, 1009))
    assert [r["name"] for r in cards][:3] == ["Анна", "Борис", "Вера"]
    assert sum(profile_complete(r) for r in cards) == 6
    assert not profile_complete(next(r for r in cards if r["tg_id"] == 1007))      # no address
    assert not profile_complete(next(r for r in cards if r["tg_id"] == 1008))      # an empty card


def test_running_it_again_resets_the_demo_cards_and_adds_nothing(conn):
    demo_seed.seed(conn)
    conn.execute("UPDATE profiles SET likes = 'changed by hand' WHERE tg_id = 1001")
    conn.commit()
    demo_seed.seed(conn)
    cards = rows(conn)
    assert len(cards) == 8
    assert next(r for r in cards if r["tg_id"] == 1001)["likes"] != "changed by hand"


def test_main_end_to_end_prints_the_environment_for_the_dev_adapter(conn, capsys):
    assert demo_seed.main([], {"DATABASE_URL": DSN}) == 0
    out = capsys.readouterr().out
    assert "8 demo cards written" in out
    assert "AUTH_ADAPTER=dev" in out and "ALLOW_DEV_AUTH=true" in out
    assert "DEV_PARTICIPANTS=1001,1002,1003,1004,1005,1006,1007,1008" in out and "ADMIN_TG_IDS=1001" in out
    assert len(rows(conn)) == 8


def test_it_leaves_the_draw_alone(conn):
    demo_seed.main([], {"DATABASE_URL": DSN})
    assert conn.execute("SELECT count(*) AS n FROM draw").fetchone()["n"] == 0
    assert conn.execute("SELECT draw_done FROM settings").fetchone()["draw_done"] is False
    conn.commit()


def test_it_refuses_a_database_that_holds_somebody_elses_card(conn, capsys):
    conn.execute("INSERT INTO profiles (tg_id, name) VALUES (424242, 'not a demo person')")
    conn.commit()
    assert demo_seed.main([], {"DATABASE_URL": DSN}) == 3
    assert "not demo cards" in capsys.readouterr().err
    assert [r["tg_id"] for r in rows(conn)] == [424242]               # untouched, nothing added


@pytest.mark.parametrize("dsn", [
    "postgresql://u:p@db.example.test:5432/santa",
    "postgresql://u:p@10.0.0.5/santa",
    "host=prod.example.test dbname=santa user=u",
])
def test_it_refuses_a_database_that_is_not_on_this_machine(dsn, capsys):
    assert demo_seed.main([], {"DATABASE_URL": dsn}) == 3
    err = capsys.readouterr().err
    assert "not on this machine" in err
    assert "example.test" not in err and "10.0.0.5" not in err and "u:p" not in err      # the DSN is never echoed


@pytest.mark.parametrize("dsn", [
    "postgresql://u:p@localhost/santa", "postgresql://u:p@127.0.0.1:55433/santa", "postgresql://u:p@[::1]/santa",
    "host=/var/run/postgresql dbname=santa",
])
def test_local_targets_pass_the_check(dsn):
    demo_seed.check_target(dsn)


def test_the_remote_override_exists_and_is_explicit():
    demo_seed.check_target("postgresql://u:p@db/santa", allow_remote=True)
    with pytest.raises(demo_seed.SeedRefused):
        demo_seed.check_target("postgresql://u:p@db/santa")


def test_usage_errors():
    assert demo_seed.main([], {}) == 2
    assert demo_seed.main(["--whatever"], {"DATABASE_URL": "postgresql://u:p@localhost/x"}) == 2


def test_the_demo_roster_is_made_up_and_the_script_cannot_reach_the_network():
    assert demo_seed.DEMO_IDS == list(range(1001, 1009))
    for card in demo_seed.DEMO_CARDS.values():
        assert not re.search(r"\d{7,}", " ".join(card.values()))          # no phone or id that could be real
        assert card.get("addr_country", "Нигдерия") == "Нигдерия"
    source = Path(demo_seed.__file__).read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(socket|http|httpx|requests|urllib|ssl|smtplib|ftplib)\b", source, re.M)
