"""A pinned pair (SANTA_PINNED_PAIRS) must leave no trace anywhere: not in any answer, flag, count,
audit line, notification, alert, log line or error. Two worlds run the same story, one with a pin
and one without, and everything that can be seen from outside must have the same shape and words."""
import logging
import re

import pytest

from tests.support import ADMIN, AFTER_LOCK, NAMES
from tests.test_alerts import FakeOps, make as make_alerts

PIN = [(1002, 1001)]                                    # 1002 gives to 1001
USERS = (ADMIN, 1002, 1003)                             # an organizer, someone the pin is about, a bystander
WORDS = re.compile(r"pinned|SANTA_PINN|закреп|\bpins?\b|\bfixed pair", re.I)


def shape(value):
    """The structure of a JSON value with every leaf replaced by its type."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [shape(v) for v in value]
    return type(value).__name__


def story(make_world, caplog, pinned):
    start = len(caplog.records)
    ops = FakeOps()
    w = make_world(notify=True, alerts=make_alerts(ops), pinned_pairs=pinned)
    seen = []                                           # (label, status, body)

    def look(label, method, path, user=None, json=None):
        r = w.call(method, path, user, json=json)
        body = r.json() if r.headers["content-type"].startswith("application/json") else r.text
        seen.append((label, r.status_code, body))
        return r

    for user in USERS:
        for path in ("/api/state", "/api/me", "/api/giftee", "/api/gift"):
            look(f"before {path} {user}", "GET", path, user)
    look("health", "GET", "/health")
    look("status before", "GET", "/api/admin/status", ADMIN)
    w.fill()
    w.clock.now = AFTER_LOCK
    look("draw", "POST", "/api/admin/draw", ADMIN, {"force": False})
    for user in USERS:
        for path in ("/api/state", "/api/me", "/api/giftee", "/api/gift"):
            look(f"after {path} {user}", "GET", path, user)
    look("status after", "GET", "/api/admin/status", ADMIN)
    look("draw again", "POST", "/api/admin/draw", ADMIN, {"force": True})
    look("resend", "POST", "/api/admin/notify/resend", ADMIN, {"kind": "draw_done"})
    look("edit", "PUT", "/api/admin/profiles/1003", ADMIN, {"confirm": True, "addr_city": "Другой"})
    look("sent", "POST", "/api/giftee/sent", 1003, {"pickup": "P-1"})
    look("status last", "GET", "/api/admin/status", ADMIN)
    look("reset", "POST", "/api/admin/reset", ADMIN, {"confirm": True})
    look("draw after reset", "POST", "/api/admin/draw", ADMIN, {"force": False})

    w.db.rollback()
    audit = [tuple(r.values()) for r in w.db.execute("SELECT action, detail FROM admin_audit ORDER BY id")]
    mail_log = [tuple(r.values()) for r in w.db.execute("SELECT kind, status FROM notify_log ORDER BY kind, tg_id")]
    bot = sorted(t for _, t in w.bot.requests)
    logs = [r.getMessage() for r in caplog.records[start:] if r.name.startswith("secret_santa")]
    out = dict(seen=seen, audit=audit, mail_log=mail_log, bot=bot, alerts=list(ops.texts), logs=logs, pairs=w.pairs())
    w.close()
    return out


@pytest.fixture()
def both(make_world, caplog):
    caplog.set_level(logging.DEBUG)
    return story(make_world, caplog, PIN), story(make_world, caplog, [])


def test_the_pin_was_really_used(both):
    with_pin, without = both
    assert with_pin["pairs"][1002] == 1001              # the setting works ...
    assert len(with_pin["pairs"]) == len(without["pairs"]) == len(NAMES)


def test_every_answer_has_the_same_status_and_shape_with_and_without_a_pin(both):
    a, b = both
    assert [x[0] for x in a["seen"]] == [x[0] for x in b["seen"]]
    for (label, status_a, body_a), (_, status_b, body_b) in zip(a["seen"], b["seen"]):
        assert status_a == status_b, label
        assert shape(body_a) == shape(body_b), label


def test_everything_else_that_can_be_seen_is_identical(both):
    a, b = both
    assert a["audit"] == b["audit"]
    assert a["mail_log"] == b["mail_log"]
    assert a["bot"] == b["bot"]
    assert a["alerts"] == b["alerts"] and a["alerts"]    # the draw alert exists, and says the same thing
    assert a["logs"] == b["logs"]


def test_the_person_the_pin_is_about_gets_the_same_shape_as_anyone_else(both):
    a, _ = both
    answers = {}
    for label, status, body in a["seen"]:
        m = re.match(r"(before|after) (/api/\w+) (\d+)$", label)
        if m:
            answers.setdefault((m.group(1), m.group(2)), {})[int(m.group(3))] = (status, shape(body))
    for key, by_user in answers.items():
        assert len(set(map(repr, by_user.values()))) == 1, key


def test_nothing_that_was_seen_mentions_a_pin(both):
    for story_ in both:
        everything = repr(story_["seen"]) + repr(story_["audit"]) + repr(story_["mail_log"]) + repr(story_["bot"]) \
            + repr(story_["alerts"]) + repr(story_["logs"])
        assert not WORDS.search(everything)


def test_the_answers_never_carry_a_flag_or_a_count_of_pins(both):
    a, _ = both
    keys = set()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                keys.add(k)
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk([body for _, _, body in a["seen"]])
    assert not [k for k in keys if re.search(r"pin|fixed|forced_pair|locked_pair|preset|manual", k, re.I)]


# --- when the settings rule a draw out ----------------------------------------------------------

BROKEN = [(1001, 4242)]                                  # a pin outside the roster
IMPOSSIBLE = [(1003, 1004), (1004, 1005), (1005, 1003)]  # the two left over could only swap


@pytest.mark.parametrize("pinned", [BROKEN, IMPOSSIBLE])
def test_a_refused_draw_says_only_that_the_settings_are_wrong(make_world, caplog, pinned):
    caplog.set_level(logging.DEBUG)
    ops = FakeOps()
    w = make_world(notify=True, alerts=make_alerts(ops), pinned_pairs=pinned)
    w.fill()
    w.clock.now = AFTER_LOCK
    r = w.call("POST", "/api/admin/draw", ADMIN, json={"force": False})
    assert r.status_code == 422
    assert r.json() == {"error": "invalid_settings", "message": "the draw settings do not allow a draw"} or \
        r.json() == {"error": "invalid_settings", "message": "the draw settings are invalid"}
    text = r.text + caplog.text + repr(ops.texts)
    assert not WORDS.search(text)
    for i in (*NAMES, 4242):
        assert str(i) not in r.text
    assert ops.texts == [] and w.scalar("SELECT count(*) FROM admin_audit") == 0
    assert w.scalar("SELECT draw_done FROM settings WHERE id = 1") is False


def test_both_ways_of_being_refused_look_the_same_from_outside(make_world):
    answers = []
    for pinned in (BROKEN, IMPOSSIBLE):
        w = make_world(pinned_pairs=pinned)
        w.fill()
        w.clock.now = AFTER_LOCK
        r = w.call("POST", "/api/admin/draw", ADMIN, json={"force": False})
        answers.append((r.status_code, shape(r.json()), sorted(r.json())))
        assert w.get("/api/state", 1003).json()["phase"] != "drawn"
        w.close()
    assert answers[0][0] == answers[1][0] and answers[0][1] == answers[1][1]


def test_a_participant_cannot_reach_the_draw_error_at_all(make_world):
    w = make_world(pinned_pairs=BROKEN)
    w.fill()
    w.clock.now = AFTER_LOCK
    r = w.call("POST", "/api/admin/draw", 1002, json={"force": False})
    assert r.status_code == 403 and r.json() == {"error": "not_admin"}


def test_a_malformed_setting_is_reported_to_the_alert_by_class_only(monkeypatch):
    """At startup the operator's own log names the variable; the ops chat gets the class of the error and nothing else."""
    from app.main import create_app
    monkeypatch.setenv("SANTA_PINNED_PAIRS", "not-a-pair")
    ops = FakeOps()
    with pytest.raises(SystemExit):                  # a plain refusal, not a traceback
        create_app(alerts=make_alerts(ops))
    assert ops.texts and "ConfigError" in ops.texts[0]
    assert not WORDS.search(repr(ops.texts)) and "not-a-pair" not in repr(ops.texts)
