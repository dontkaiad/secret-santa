import os
import types

import pytest
from itsdangerous import URLSafeTimedSerializer

from app import db
from app.auth import load_adapter
from app.auth.dev import DevAdapter
from app.auth.heylark import HeylarkAdapter, read_session
from app.config import Settings, load_settings

SECRET = "test-secret"
DSN = os.environ.get("TEST_DATABASE_URL", "")


def token(payload, secret=SECRET):
    return URLSafeTimedSerializer(secret, salt="heylark.session").dumps(payload)


def req(cookies=None, headers=None):
    return types.SimpleNamespace(cookies=cookies or {}, headers=headers or {})


# --- session cookie -------------------------------------------------------

def test_read_session_valid():
    assert read_session(token({"tg_id": 1001}), SECRET) == 1001


@pytest.mark.parametrize("bad", [None, "", "garbage"])
def test_read_session_garbage(bad):
    assert read_session(bad, SECRET) is None


def test_read_session_wrong_secret():
    assert read_session(token({"tg_id": 1001}, "other"), SECRET) is None


def test_read_session_wrong_salt():
    forged = URLSafeTimedSerializer(SECRET, salt="other").dumps({"tg_id": 1001})
    assert read_session(forged, SECRET) is None


@pytest.mark.parametrize("payload", [{"tg_id": "1001"}, {"tg_id": True}, {}, [1001]])
def test_read_session_bad_payload(payload):
    assert read_session(token(payload), SECRET) is None


def test_read_session_expired():
    assert read_session(token({"tg_id": 1001}), SECRET, max_age=-1) is None


# --- dev adapter ----------------------------------------------------------

def test_dev_adapter_requires_flag():
    with pytest.raises(RuntimeError):
        DevAdapter(Settings())


def test_dev_adapter_header():
    a = DevAdapter(Settings(allow_dev_auth=True, dev_participants=[1002]))
    assert a.get_tg_id(req(headers={"x-user-id": "1002"})) == 1002
    assert a.get_tg_id(req(headers={"x-user-id": "nope"})) is None
    assert a.get_tg_id(req()) is None


def test_dev_adapter_roster_is_the_access_list():
    a = DevAdapter(Settings(allow_dev_auth=True, dev_participants=[1002, 1003]))
    assert [p.tg_id for p in a.list_participants()] == [1002, 1003]
    assert a.has_access(1002) is True
    assert a.has_access(1004) is False


# --- loader ---------------------------------------------------------------

def test_load_dev_adapter():
    s = load_settings({"AUTH_ADAPTER": "dev", "ALLOW_DEV_AUTH": "true"})
    assert isinstance(load_adapter(s), DevAdapter)


def test_load_custom_adapter():
    s = Settings(auth_adapter="app.auth.dev:DevAdapter", allow_dev_auth=True)
    assert isinstance(load_adapter(s), DevAdapter)


def test_load_rejects_unknown_name():
    with pytest.raises(RuntimeError):
        load_adapter(Settings(auth_adapter="whatever"))


def test_heylark_adapter_requires_config():
    with pytest.raises(RuntimeError):
        HeylarkAdapter(Settings())


# --- heylark adapter against grants/people (needs PostgreSQL) -------------

@pytest.fixture()
def adapter():
    if not DSN:
        pytest.skip("TEST_DATABASE_URL is not set")
    conn = db.connect(DSN)
    try:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.execute(
            "CREATE TABLE grants (tg_id BIGINT NOT NULL, app TEXT NOT NULL, role TEXT, "
            "status TEXT NOT NULL, PRIMARY KEY (tg_id, app))"
        )
        conn.execute("CREATE TABLE people (tg_id BIGINT PRIMARY KEY, display_name TEXT)")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO grants (tg_id, app, status) VALUES (%s, %s, %s)",
                [(1001, "santa-test", "approved"), (1002, "santa-test", "pending"),
                 (1003, "santa-test", "denied"), (1004, "other-app", "approved"),
                 (1005, "santa-test", "approved")],
            )
        conn.execute("INSERT INTO people VALUES (1001, 'Участник A')")
        conn.commit()
    finally:
        conn.close()
    return HeylarkAdapter(Settings(session_secret=SECRET, auth_database_url=DSN,
                                   auth_app_name="santa-test"))


def test_has_access_only_for_approved_grant_of_this_app(adapter):
    assert adapter.has_access(1001) is True
    assert adapter.has_access(1002) is False  # pending
    assert adapter.has_access(1003) is False  # denied
    assert adapter.has_access(1004) is False  # other app
    assert adapter.has_access(9999) is False  # no row


def test_get_tg_id_from_cookie(adapter):
    assert adapter.get_tg_id(req(cookies={"hl_session": token({"tg_id": 1001})})) == 1001
    assert adapter.get_tg_id(req()) is None


def test_display_name(adapter):
    assert adapter.get_display_name(1001) == "Участник A"
    assert adapter.get_display_name(1005) is None


def test_list_participants_only_approved_for_app(adapter):
    participants = adapter.list_participants()
    assert [p.tg_id for p in participants] == [1001, 1005]
    assert participants[0].name == "Участник A"
    assert participants[1].name is None


def test_has_access_matches_roster(adapter):
    roster = {p.tg_id for p in adapter.list_participants()}
    for tg_id in (1001, 1002, 1003, 1004, 1005, 9999):
        assert adapter.has_access(tg_id) == (tg_id in roster)
