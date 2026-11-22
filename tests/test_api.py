import json
import logging
import re

import pytest

from app import audit
from app.alerts import Alerts
from app.config import Settings
from app.main import create_app
from tests.support import (
    ADMIN, AFTER_LOCK, LOCK, NAMES, OUTSIDER, SITE, T0, Clock, FakeAdapter,
)
from datetime import timedelta

# --- auth matrix: every endpoint ------------------------------------------

ENDPOINTS = [
    ("GET", "/api/state", False),
    ("GET", "/api/me", False),
    ("PUT", "/api/me", False),
    ("GET", "/api/giftee", False),
    ("POST", "/api/giftee/sent", False),
    ("GET", "/api/gift", False),
    ("GET", "/api/admin/status", True),
    ("POST", "/api/admin/draw", True),
    ("POST", "/api/admin/reset", True),
    ("POST", "/api/admin/notify/resend", True),
    ("PUT", "/api/admin/profiles/1002", True),
]
IDS = [f"{m} {p}" for m, p, _ in ENDPOINTS]


@pytest.mark.parametrize("method,path,admin_only", ENDPOINTS, ids=IDS)
def test_no_session_is_401(world, method, path, admin_only):
    r = world.call(method, path, user=None)
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


@pytest.mark.parametrize("method,path,admin_only", ENDPOINTS, ids=IDS)
def test_no_grant_is_403(world, method, path, admin_only):
    r = world.call(method, path, user=OUTSIDER)
    assert r.status_code == 403
    assert r.json() == {"error": "no_access"}


@pytest.mark.parametrize("method,path,admin_only", [e for e in ENDPOINTS if e[2]],
                         ids=[f"{m} {p}" for m, p, a in ENDPOINTS if a])
def test_non_admin_on_admin_route_is_403(world, method, path, admin_only):
    r = world.call(method, path, user=1002, json={"confirm": True, "likes": "x"})
    assert r.status_code == 403
    assert r.json() == {"error": "not_admin"}


def test_no_grant_cannot_use_admin_routes_even_if_listed_as_admin(make_world):
    w = make_world(admin_tg_ids=[OUTSIDER])
    assert w.get("/api/admin/status", OUTSIDER).status_code == 403


# --- cross-site protection, content type, caching --------------------------

UNSAFE = [(m, p) for m, p, _ in ENDPOINTS if m != "GET"]


@pytest.mark.parametrize("method,path", UNSAFE)
@pytest.mark.parametrize("origin", ["https://evil.example.test", "https://santa.example.test.evil.test",
                                    "http://santa.example.test", "null", None])
def test_foreign_or_missing_origin_rejected(world, method, path, origin):
    r = world.call(method, path, ADMIN, json={"confirm": True, "likes": "x", "force": True},
                   origin=origin)
    assert r.status_code == 403
    assert r.json() == {"error": "bad_origin"}
    assert world.scalar("SELECT count(*) FROM draw") == 0
    assert world.scalar("SELECT count(*) FROM profiles") == 0


def test_own_origin_accepted_with_trailing_slash_and_case(world):
    for origin in (SITE + "/", SITE.upper()):
        assert world.call("PUT", "/api/me", 1002, json={"likes": "a"}, origin=origin).status_code == 200


@pytest.mark.parametrize("content_type,data", [
    ("text/plain", '{"likes": "x"}'),
    ("application/x-www-form-urlencoded", "likes=x"),
    ("multipart/form-data; boundary=x", "--x--"),
])
def test_non_json_content_type_rejected(world, content_type, data):
    r = world.client.put("/api/me", content=data,
                         headers={"origin": SITE, "x-user-id": "1002", "content-type": content_type})
    assert r.status_code == 415
    assert r.json() == {"error": "unsupported_media_type"}


def test_get_is_not_origin_checked(world):
    assert world.get("/api/state", 1002, origin="https://evil.example.test").status_code == 200


def test_site_url_unset_fails_closed(make_world):
    w = make_world(site_url="")
    assert w.call("PUT", "/api/me", 1002, json={"likes": "a"}).json() == {"error": "origin_not_configured"}


def test_site_url_unset_is_allowed_for_dev_auth(make_world):
    w = make_world(site_url="", allow_dev_auth=True)
    assert w.call("PUT", "/api/me", 1002, json={"likes": "a"}, origin=None).status_code == 200


@pytest.mark.parametrize("method,path,admin_only", ENDPOINTS, ids=IDS)
def test_api_responses_are_no_store(world, method, path, admin_only):
    for user in (None, OUTSIDER, 1002, ADMIN):
        r = world.call(method, path, user)
        assert r.headers["cache-control"] == "no-store", (user, r.status_code)


def test_error_responses_are_no_store(world):
    r = world.call("PUT", "/api/me", 1002, origin="https://evil.example.test")
    assert r.headers["cache-control"] == "no-store"
    assert world.client.get("/api/nope").headers["cache-control"] == "no-store"


# --- startup ---------------------------------------------------------------

def test_startup_warns_when_lock_not_set(caplog):
    with caplog.at_level(logging.WARNING, logger="secret_santa"):
        create_app(Settings(site_url=SITE), FakeAdapter(NAMES), lambda: None, Clock())
    assert "PROFILES_LOCK_AT" in caplog.text


def test_startup_quiet_when_configured(caplog):
    with caplog.at_level(logging.WARNING, logger="secret_santa"):
        create_app(Settings(site_url=SITE, profiles_lock_at=LOCK, notify_bot_token="x"),
                   FakeAdapter(NAMES),
                   lambda: None, Clock(), alerts=Alerts("ops-token", 1))
    assert caplog.text == ""


# --- /api/state --------------------------------------------------------------

def test_state_shape_and_no_card_contents(world):
    world.fill()
    r = world.get("/api/state", 1002)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"now", "phase", "profiles_locked", "lock_at", "draw_at", "drawn_at", "gift_deadline",
                         "timezone", "event_name", "budget", "is_admin", "participants"}
    assert body["drawn_at"] is None
    assert body["now"] == "2026-12-01T10:00:00Z" and body["lock_at"] == "2026-12-01T12:00:00Z"
    assert body["phase"] == "collecting" and body["is_admin"] is False
    assert all(set(p) == {"name", "ready", "is_me"} for p in body["participants"])
    assert [p["name"] for p in body["participants"]] == sorted(NAMES.values(), key=str.casefold)
    assert [p["name"] for p in body["participants"] if p["is_me"]] == ["Борис"]
    assert all(p["ready"] for p in body["participants"])
    for marker in ("секрет-", "улица-", "фио-"):
        assert marker not in r.text


def test_state_names_the_zone_dates_are_shown_in(make_world):
    assert make_world().get("/api/state", 1002).json()["timezone"] == "Europe/Moscow"
    assert make_world(display_timezone="Asia/Tokyo").get("/api/state", 1002).json()["timezone"] == "Asia/Tokyo"


def test_state_ready_flag_and_admin_flag(world):
    world.fill(1002)
    body = world.get("/api/state", ADMIN).json()
    assert body["is_admin"] is True
    ready = {p["name"]: p["ready"] for p in body["participants"]}
    assert ready["Борис"] is True and ready["Вера"] is False


def test_state_phases(world):
    assert world.get("/api/state", 1002).json()["phase"] == "collecting"
    world.clock.now = AFTER_LOCK
    body = world.get("/api/state", 1002).json()
    assert body["phase"] == "locked" and body["profiles_locked"] is True


# --- /api/me ------------------------------------------------------------------

def test_me_is_created_on_first_visit_with_name_hint(world):
    r = world.get("/api/me", 1003)
    body = r.json()
    assert body["name"] == "Вера" and body["ready"] is False and body["locked"] is False
    assert world.scalar("SELECT count(*) FROM profiles") == 1


def test_me_reports_the_same_limits_the_server_enforces(world):
    from app.cards import CARD_FIELDS, MAX_LENGTHS
    limits = world.get("/api/me", 1002).json()["limits"]
    assert limits == MAX_LENGTHS and set(limits) == set(CARD_FIELDS)
    for field, limit in MAX_LENGTHS.items():
        ok = world.call("PUT", "/api/me", 1002, json={field: "я" * limit})
        assert ok.status_code == 200, field
        too_long = world.call("PUT", "/api/me", 1002, json={field: "я" * (limit + 1)})
        assert too_long.status_code == 422 and too_long.json()["fields"] == [field], field
    # phone and postcode are only length-limited, never format-checked
    odd = world.call("PUT", "/api/me", 1002, json={"addr_phone": "+7 (999) abc-12", "addr_zip": "SW1A 1AA"})
    assert odd.status_code == 200 and odd.json()["addr_zip"] == "SW1A 1AA"


def test_put_me_updates_and_strips(world):
    r = world.call("PUT", "/api/me", 1002, json={"likes": "  чай  ", "addr_city": "Город"})
    assert r.status_code == 200 and r.json()["likes"] == "чай"
    assert world.get("/api/me", 1002).json()["addr_city"] == "Город"


def test_put_me_partial_keeps_other_fields(world):
    world.call("PUT", "/api/me", 1002, json={"likes": "чай", "dislikes": "кофе"})
    world.call("PUT", "/api/me", 1002, json={"likes": "какао"})
    body = world.get("/api/me", 1002).json()
    assert body["likes"] == "какао" and body["dislikes"] == "кофе"


def test_put_me_only_touches_own_card(world):
    world.fill(1003)
    world.call("PUT", "/api/me", 1002, json={"likes": "чай", "tg_id": 1003})
    assert "секрет-1003" in world.get("/api/me", 1003).json()["likes"]


def test_put_me_rejects_unknown_fields_and_long_values_without_echo(world):
    r = world.call("PUT", "/api/me", 1002, json={"tg_id": 1003})
    assert r.status_code == 422 and r.json()["error"] == "invalid_request"
    r = world.call("PUT", "/api/me", 1002, json={"likes": "ы" * 5000})
    assert r.status_code == 422 and r.json() == {"error": "invalid_request", "fields": ["likes"]}
    assert "ыыы" not in r.text


def test_put_me_locked_is_423_and_changes_nothing(world):
    world.call("PUT", "/api/me", 1002, json={"likes": "до замка"})
    world.clock.now = AFTER_LOCK
    r = world.call("PUT", "/api/me", 1002, json={"likes": "после замка"})
    assert r.status_code == 423 and r.json() == {"error": "profiles_locked"}
    body = world.get("/api/me", 1002).json()
    assert body["likes"] == "до замка" and body["locked"] is True


def test_put_me_locked_after_draw_too(world):
    world.fill()
    world.draw()
    assert world.call("PUT", "/api/me", 1002, json={"likes": "x"}).status_code == 423


def test_put_me_without_lock_setting_is_always_editable(make_world):
    w = make_world(profiles_lock_at=None)
    w.fill()
    w.clock.now = AFTER_LOCK
    w.draw()
    assert w.call("PUT", "/api/me", 1002, json={"likes": "новое"}).status_code == 200


# --- /api/giftee -------------------------------------------------------------

def test_giftee_before_draw_is_too_early(world):
    assert world.get("/api/giftee", 1002).json() == {"drawn": False}


def test_giftee_is_only_the_callers_own(world):
    world.fill()
    world.draw()
    pairs = world.pairs()
    for me in NAMES:
        r = world.get("/api/giftee", me)
        body = r.json()
        target = pairs[me]
        assert body["assigned"] is True and body["name"] == NAMES[target]
        assert f"секрет-{target}" in body["likes"] and f"улица-{target}" == body["address"]["line"]
        assert set(body["address"]) == {"fio", "country", "city", "zip", "line", "phone"}
        for other in NAMES:
            if other != target:
                assert f"-{other}" not in r.text, (me, other)
        assert body["budget"] == "1000" and body["gift_deadline"] == "2026-12-11T12:00:00Z"


def test_giftee_card_ready_flag(world):
    world.fill(1001, 1002, 1003, 1004)             # 1005 never filled in
    world.draw(force=True)
    pairs = world.pairs()
    for giver, receiver in pairs.items():
        body = world.get("/api/giftee", giver).json()
        assert body["card_ready"] is (receiver != 1005)
        if receiver == 1005:
            assert body["likes"] == "" and body["address"]["line"] == "" and body["name"] == "Дина"


def test_giftee_cannot_be_steered_by_parameters(world):
    world.fill()
    world.draw()
    plain = world.get("/api/giftee", 1002).json()
    for victim in (1001, 1003, 1004, 1005):
        for key in ("tg_id", "id", "user", "user_id", "giver", "receiver", "giftee"):
            r = world.get("/api/giftee", 1002, params={key: victim},
                          headers={"x-tg-id": str(victim), "x-forwarded-user": str(victim)})
            assert r.json() == plain
    # and nothing exists at path-style variants
    for path in ("/api/giftee/1003", "/api/giftee/1003/", "/api/cards/1003", "/api/profiles/1003",
                 "/api/users/1003", "/api/participants/1003", "/api/me/1003"):
        for method in ("GET", "PUT", "POST"):
            assert world.call(method, path, 1002).status_code in (404, 405)


def test_only_one_route_has_a_path_parameter_and_it_is_write_only(world):
    with_params = [(r.path, set(r.methods)) for r in world.app.routes if "{" in r.path]
    assert with_params == [("/api/admin/profiles/{tg_id}", {"PUT"})]


def test_get_routes_are_an_explicit_allowlist(world):
    gets = {r.path for r in world.app.routes if "GET" in getattr(r, "methods", ())}
    # /api/gift is the one route that reads the draw by RECEIVER: it gives a receiver only the facts about
    # the gift coming to them (sent?, when, tracking number) and never the giver or anything that points
    # to the giver. /api/giftee is the other direction (a giver's own giftee). Neither takes an id.
    assert gets == {"/health", "/api/state", "/api/me", "/api/giftee", "/api/gift", "/api/admin/status"}


def test_giftee_without_assignment(world):
    world.fill()
    world.draw()
    world.db.execute("DELETE FROM draw WHERE giver_tg_id = 1003")
    world.db.commit()
    assert world.get("/api/giftee", 1003).json() == {"drawn": True, "assigned": False}


def test_sent_before_draw_is_409(world):
    assert world.call("POST", "/api/giftee/sent", 1002).status_code == 409


def test_sent_marks_only_the_callers_row_and_is_idempotent(world):
    world.fill()
    world.draw()
    r1 = world.call("POST", "/api/giftee/sent", 1002)
    assert r1.status_code == 200 and r1.json()["gift_status"] == "sent"
    world.clock.now = AFTER_LOCK + timedelta(hours=5)
    r2 = world.call("POST", "/api/giftee/sent", 1002)
    assert r2.json() == r1.json()                     # sent_at is not overwritten
    assert world.scalar("SELECT count(*) FROM draw WHERE gift_status = 'sent'") == 1
    assert world.get("/api/giftee", 1002).json()["gift_status"] == "sent"


# --- admin: status -----------------------------------------------------------

def test_admin_status_counters_and_incomplete_names(world):
    world.fill(1001, 1002, 1003)
    body = world.get("/api/admin/status", ADMIN).json()
    assert body["participants_total"] == 5 and body["participants_ready"] == 3
    assert body["incomplete"] == ["Глеб", "Дина"]
    assert body["draw_done"] is False and body["can_run_draw"] is False
    assert body["undelivered"] == []


def test_admin_status_after_draw_has_only_counters(world):
    world.fill()
    world.draw()
    world.call("POST", "/api/giftee/sent", 1002)
    r = world.get("/api/admin/status", ADMIN)
    body = r.json()
    assert body["phase"] == "drawn" and body["draw_done"] is True and body["can_run_draw"] is False
    assert body["gifts_sent"] == 1 and body["gifts_total"] == 5
    text = r.text.lower()
    for word in ("giver", "receiver", "pair", "pinned"):
        assert word not in text


def test_admin_status_lists_who_can_be_picked_for_editing_and_the_limits(world):
    from app.cards import MAX_LENGTHS
    world.fill(1002)
    body = world.get("/api/admin/status", ADMIN).json()
    assert body["limits"] == MAX_LENGTHS
    assert [p["name"] for p in body["participants"]] == ["Анна", "Борис", "Вера", "Глеб", "Дина"]
    assert {p["id"]: p["ready"] for p in body["participants"]} == {1001: False, 1002: True, 1003: False, 1004: False, 1005: False}
    assert all(set(p) == {"id", "name", "ready"} for p in body["participants"])
    assert body["announced"] == 0
    assert "секрет" not in world.get("/api/admin/status", ADMIN).text      # no card contents


def test_admin_status_counts_announcements(make_world):
    w = make_world(notify=True)
    w.fill()
    w.bot.always[1003] = "forbidden"
    w.draw()
    body = w.get("/api/admin/status", ADMIN).json()
    assert body["announced"] == 4 and body["undelivered_count"] == 1


def test_admin_status_undelivered_names_only_for_non_pair_kinds(world):
    with world.db.cursor() as cur:
        cur.executemany(
            "INSERT INTO notify_log (tg_id, kind, status, attempts, error) VALUES (%s, %s, %s, 1, %s)",
            [(1003, "fill_reminder", "failed", "network_error"), (1004, "draw_done", "blocked", "forbidden"),
             (1005, "gift_sent", "blocked", "forbidden"), (1002, "draw_done", "sent", ""),
             (1001, "gift_sent", "sending", "")])
    world.db.commit()
    body = world.get("/api/admin/status", ADMIN).json()
    assert body["undelivered"] == [{"name": "Глеб", "kind": "draw_done", "status": "blocked"},
                                   {"name": "Вера", "kind": "fill_reminder", "status": "failed"}]
    assert body["undelivered_gift_sent"] == 1
    assert body["undelivered_count"] == 3 and body["notifications_unconfirmed"] == 1
    assert "Дина" not in json.dumps(body["undelivered"], ensure_ascii=False)


# --- admin: draw / reset -----------------------------------------------------

def test_draw_response_has_no_pairs(world):
    world.fill()
    world.clock.now = AFTER_LOCK
    r = world.call("POST", "/api/admin/draw", ADMIN, json={})
    assert r.status_code == 200 and r.json() == {"ok": True, "participants": 5, "forced": False}
    assert len(world.pairs()) == 5


def test_draw_twice_is_409(world):
    world.fill()
    world.draw()
    r = world.call("POST", "/api/admin/draw", ADMIN, json={})
    assert r.status_code == 409 and r.json()["error"] == "already_done"


def test_draw_before_lock_is_409_even_for_admin(world):
    world.fill()
    r = world.call("POST", "/api/admin/draw", ADMIN, json={"force": True})
    assert r.status_code == 409 and r.json()["error"] == "too_early"
    assert world.scalar("SELECT count(*) FROM draw") == 0


def test_draw_incomplete_lists_names_and_force_overrides(world):
    world.fill(1001, 1002, 1003)
    world.clock.now = AFTER_LOCK
    r = world.call("POST", "/api/admin/draw", ADMIN, json={})
    body = r.json()
    assert r.status_code == 409 and body["error"] == "incomplete_cards"
    assert body["incomplete"] == ["Глеб", "Дина"] and body["incomplete_count"] == 2
    assert world.scalar("SELECT count(*) FROM draw") == 0
    forced = world.call("POST", "/api/admin/draw", ADMIN, json={"force": True})
    assert forced.status_code == 200 and forced.json()["forced"] is True
    row = world.db.execute("SELECT action, detail FROM admin_audit").fetchone()
    assert row == {"action": "draw_force", "detail": "incomplete=2"}


def test_draw_rejects_unknown_body_fields(world):
    assert world.call("POST", "/api/admin/draw", ADMIN, json={"pairs": []}).status_code == 422


def test_invalid_pinned_error_has_no_ids(make_world):
    w = make_world(pinned_pairs=[(1001, 4242)])
    w.fill()
    w.clock.now = AFTER_LOCK
    r = w.call("POST", "/api/admin/draw", ADMIN, json={})
    assert r.status_code == 422 and r.json()["error"] == "invalid_settings"
    assert "4242" not in r.text and "1001" not in r.text and "pin" not in r.text.lower()


def test_pinned_pair_is_honoured_but_never_shown(make_world):
    w = make_world(pinned_pairs=[(1002, 1001)])
    w.fill()
    r = w.draw()
    assert w.pairs()[1002] == 1001
    assert r.json() == {"ok": True, "participants": 5, "forced": False}
    for path in ("/api/admin/status", "/api/state"):
        assert "pinned" not in w.get(path, ADMIN).text.lower()


def test_reset_needs_confirm_and_a_finished_draw(world):
    world.fill()
    world.clock.now = AFTER_LOCK
    assert world.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 409
    world.draw()
    assert world.call("POST", "/api/admin/reset", ADMIN, json={}).status_code == 400
    assert world.scalar("SELECT count(*) FROM draw") == 5
    assert world.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).json() == {"ok": True}
    assert world.scalar("SELECT count(*) FROM draw") == 0
    assert world.scalar("SELECT draw_done FROM settings") is False
    world.draw()                                      # can be drawn again


# --- admin: editing someone's card --------------------------------------------

def test_admin_edit_returns_only_changed_field_names(world):
    world.fill(1002)
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                   json={"confirm": True, "addr_city": "Новый город", "likes": "секрет-1002",
                         "dislikes": "лакрица"})
    assert r.status_code == 200
    assert r.json() == {"updated_fields": ["dislikes", "addr_city"]}
    assert "Новый город" not in r.text and "лакрица" not in r.text
    assert world.get("/api/me", 1002).json()["addr_city"] == "Новый город"


def test_admin_edit_works_after_the_lock(world):
    world.fill(1002)
    world.clock.now = AFTER_LOCK
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"confirm": True, "addr_zip": "111"}).json() == {"updated_fields": ["addr_zip"]}


def test_admin_edit_requires_confirm_fields_and_a_participant(world):
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"likes": "x"}).json() == {"error": "confirmation_required"}
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"confirm": True}).json() == {"error": "no_fields"}
    r = world.call("PUT", "/api/admin/profiles/777777", ADMIN, json={"confirm": True, "likes": "x"})
    assert r.status_code == 404 and r.json() == {"error": "not_found"}
    assert "777777" not in r.text
    assert world.scalar("SELECT count(*) FROM profiles") == 0


def test_admin_edit_unchanged_value_reports_nothing_and_logs_nothing(world):
    world.fill(1002)
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                   json={"confirm": True, "addr_zip": "000"})
    assert r.json() == {"updated_fields": []}
    assert world.scalar("SELECT count(*) FROM admin_audit") == 0


def test_there_is_no_way_to_read_a_card_through_the_admin_route(world):
    world.fill(1002)
    assert world.call("GET", "/api/admin/profiles/1002", ADMIN).status_code == 405
    assert world.call("PUT", "/api/admin/profiles/abc", ADMIN,
                      json={"confirm": True, "likes": "x"}).json() == {
        "error": "invalid_request", "fields": ["tg_id"]}


# --- audit whitelist ------------------------------------------------------------

@pytest.mark.parametrize("detail", [
    "1001:1002", "1002", "likes=секрет", "addr_zip=111", "likes,", "likes,bogus", "incomplete=x",
    "a" * 50, "likes\nname",
])
def test_audit_rejects_anything_but_field_names_and_counts(world, detail):
    with pytest.raises(ValueError) as exc:
        audit.record(world.db, ADMIN, "edit_profile", detail=detail)
    assert detail not in str(exc.value)
    world.db.rollback()
    assert world.scalar("SELECT count(*) FROM admin_audit") == 0


@pytest.mark.parametrize("action", ["peek", "draw_pairs", ""])
def test_audit_rejects_unknown_actions(world, action):
    with pytest.raises(ValueError):
        audit.record(world.db, ADMIN, action)


@pytest.mark.parametrize("detail", ["", "likes", "name,addr_zip,addr_phone", "incomplete=3"])
def test_audit_accepts_allowed_details(world, detail):
    audit.record(world.db, ADMIN, "edit_profile", detail=detail)
    world.db.commit()


def test_everything_the_app_wrote_to_audit_passes_the_whitelist(world):
    world.fill(1001, 1002, 1003)
    world.call("PUT", "/api/admin/profiles/1002", ADMIN, json={"confirm": True, "likes": "новое"})
    world.draw(force=True)
    world.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
    rows = world.db.execute("SELECT action, detail, target_tg_id FROM admin_audit ORDER BY id").fetchall()
    assert [r["action"] for r in rows] == ["edit_profile", "draw_force", "reset"]
    assert all(audit.is_allowed(r["action"], r["detail"]) for r in rows)
    assert [r["target_tg_id"] for r in rows] == [1002, None, None]


# --- the admin never sees pairs ----------------------------------------------------

def test_admin_responses_never_contain_pairs_or_other_cards(make_world):
    w = make_world(pinned_pairs=[(1002, 1001)])
    w.fill()
    bodies = [w.draw().text]
    bodies += [w.get(p, ADMIN).text for p in ("/api/state", "/api/admin/status")]
    bodies.append(w.call("POST", "/api/admin/draw", ADMIN, json={}).text)
    bodies.append(w.call("PUT", "/api/admin/profiles/1003", ADMIN,
                         json={"confirm": True, "likes": "иное"}).text)
    own_target = w.pairs()[ADMIN]
    bodies.append(w.get("/api/giftee", ADMIN).text)       # the admin's own giftee is theirs to see
    joined = "\n".join(bodies)
    for other in NAMES:
        if other != own_target:
            assert f"-{other}" not in joined, other
    for word in ("giver", "receiver"):
        assert word not in joined.lower()
    # nobody's id/pair is in the audit trail either
    for row in w.db.execute("SELECT detail FROM admin_audit"):
        assert not re.search(r"\d{4}:\d{4}", row["detail"])


# --- the draw tile on the home screen: a status and two moments, for everybody ----------------

def test_state_tells_every_participant_when_the_draw_happened(world):
    world.fill()
    assert world.get("/api/state", 1002).json()["drawn_at"] is None
    world.draw()
    for user in (1002, 1003, ADMIN):
        body = world.get("/api/state", user).json()
        assert body["phase"] == "drawn" and body["drawn_at"] == "2026-12-01T13:00:00Z"
        assert body["draw_at"] == "2026-12-02T12:00:00Z"


def test_the_draw_moment_is_stored_in_the_draw_transaction(world):
    world.fill()
    world.draw()
    assert world.scalar("SELECT drawn_at FROM settings WHERE id = 1").strftime("%Y-%m-%dT%H:%M:%SZ") == "2026-12-01T13:00:00Z"
    assert world.scalar("SELECT draw_done FROM settings WHERE id = 1") is True


def test_reset_takes_the_draw_moment_back(world):
    world.fill()
    world.draw()
    r = world.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
    assert r.status_code == 200, r.text
    body = world.get("/api/state", 1002).json()
    assert body["drawn_at"] is None and body["phase"] != "drawn"


def test_state_after_the_draw_still_has_no_pairs_and_no_admin_data(world):
    import re
    world.fill()
    world.draw()
    pairs = world.pairs()
    for user in (1002, ADMIN):
        r = world.get("/api/state", user)
        assert set(r.json()) == {"now", "phase", "profiles_locked", "lock_at", "draw_at", "drawn_at", "gift_deadline",
                                 "timezone", "event_name", "budget", "is_admin", "participants"}
        assert all(set(p) == {"name", "ready", "is_me"} for p in r.json()["participants"])
        assert not re.search(r"giver|receiver|assigned|incomplete|undelivered|notif", r.text)
        for giver, receiver in pairs.items():
            assert f"{giver}:{receiver}" not in r.text and str(giver) not in r.text and str(receiver) not in r.text
    # the same plain participant gets nothing from the organizer's endpoints
    for method, path in (("GET", "/api/admin/status"), ("POST", "/api/admin/draw"), ("POST", "/api/admin/reset")):
        assert world.call(method, path, 1002).status_code == 403


# --- the organizer's edit touches only the fields it names ------------------------------------

def _card(world, tg_id):
    """Every stored column of a card, as bytes, so 'unchanged' means byte for byte."""
    from app.cards import CARD_FIELDS
    world.db.rollback()
    row = world.db.execute("SELECT * FROM profiles WHERE tg_id = %s", (tg_id,)).fetchone()
    return {f: row[f].encode("utf-8") for f in CARD_FIELDS}, row["updated_at"]


FULL = {"name": "Борис Б.", "likes": "чай, книги\nи ещё", "dislikes": "лакрица  ", "addr_fio": "Имя Фамилия",
        "addr_country": "Страна", "addr_city": "Город", "addr_zip": "000 111", "addr_line": "ул. Тестовая, 1\nкв. 2",
        "addr_phone": "+0 (00) 000"}


@pytest.fixture()
def full_card(world):
    r = world.call("PUT", "/api/me", 1002, json=FULL)
    assert r.status_code == 200, r.text
    return world


@pytest.mark.parametrize("field", list(FULL))
def test_editing_one_field_leaves_every_other_field_byte_for_byte(full_card, field):
    world = full_card
    before, _ = _card(world, 1002)
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN, json={"confirm": True, field: "новое значение"})
    assert r.json() == {"updated_fields": [field]}
    after, _ = _card(world, 1002)
    assert after[field] == "новое значение".encode()
    assert {f: v for f, v in after.items() if f != field} == {f: v for f, v in before.items() if f != field}


def test_editing_the_address_leaves_name_likes_and_dislikes_alone(full_card):
    world = full_card
    before, _ = _card(world, 1002)
    address = {"addr_fio": "Другой Человек", "addr_country": "Другая", "addr_city": "Другой", "addr_zip": "9",
               "addr_line": "иная улица", "addr_phone": "+9"}
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN, json={"confirm": True, **address})
    assert sorted(r.json()["updated_fields"]) == sorted(address)
    after, _ = _card(world, 1002)
    for f in ("name", "likes", "dislikes"):
        assert after[f] == before[f] == FULL[f].strip().encode()          # stored trimmed, then never touched
    assert all(after[f] == v.encode() for f, v in address.items())


def test_the_same_value_again_changes_nothing_not_even_the_timestamp_or_the_log(full_card):
    world = full_card
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"confirm": True, "addr_city": "Новый"}).json() == {"updated_fields": ["addr_city"]}
    before, stamp = _card(world, 1002)
    logged = world.scalar("SELECT count(*) FROM admin_audit")
    for _ in range(2):
        r = world.call("PUT", "/api/admin/profiles/1002", ADMIN, json={"confirm": True, "addr_city": "Новый"})
        assert r.json() == {"updated_fields": []}
    after, stamp_after = _card(world, 1002)
    assert after == before and stamp_after == stamp
    assert world.scalar("SELECT count(*) FROM admin_audit") == logged


def test_a_field_that_is_not_sent_is_never_empty_and_null_means_not_sent(full_card):
    world = full_card
    before, _ = _card(world, 1002)
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                   json={"confirm": True, "name": "Только имя", "likes": None, "addr_line": None})
    assert r.json() == {"updated_fields": ["name"]}
    after, _ = _card(world, 1002)
    assert after["likes"] == before["likes"] and after["addr_line"] == before["addr_line"]
    # nothing named at all is refused, it does not "clear everything"
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"confirm": True, "likes": None}).json() == {"error": "no_fields"}
    assert _card(world, 1002)[0]["likes"] == before["likes"]


def test_a_field_sent_empty_on_purpose_is_cleared_and_only_that_one(full_card):
    world = full_card
    before, _ = _card(world, 1002)
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN, json={"confirm": True, "dislikes": ""})
    assert r.json() == {"updated_fields": ["dislikes"]}
    after, _ = _card(world, 1002)
    assert after["dislikes"] == b""
    assert {f: v for f, v in after.items() if f != "dislikes"} == {f: v for f, v in before.items() if f != "dislikes"}
    # clearing it again is a no-op
    assert world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                      json={"confirm": True, "dislikes": ""}).json() == {"updated_fields": []}


def test_the_audit_and_the_answer_hold_field_names_never_values(full_card):
    world = full_card
    r = world.call("PUT", "/api/admin/profiles/1002", ADMIN,
                   json={"confirm": True, "likes": "СЕКРЕТНОЕ-ЗНАЧЕНИЕ", "addr_phone": ""})
    assert r.json() == {"updated_fields": ["likes", "addr_phone"]}
    assert "СЕКРЕТНОЕ" not in r.text
    detail = world.scalar("SELECT detail FROM admin_audit ORDER BY id DESC LIMIT 1")
    assert detail == "likes,addr_phone" and "СЕКРЕТНОЕ" not in detail
